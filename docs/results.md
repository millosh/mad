# Experiment log

## 0.6 · Module contracts (M0) and simulation (M1)

The experiments use synthetic workloads and disposable local resources. Results describe the scenarios tested.

| Experiment | Observation | Limit |
| --- | --- | --- |
| Bootstrap closure | A cyclic dependency can leave every running service redundant and every cold start impossible. | Finite model with no resource contention. |
| Driver ownership | A process dying just before or just after a write can leave the same durable intent. The owner holds ambiguous operations for reconciliation. | Linux pseudo-terminal, no physical device. |
| Independent lifecycle | All 18 combinations of three clients and one paused device preserved identity after reordering and restart. | Trusted endpoint provisioning. |
| Renewable quotas | 36 workload combinations respected both per-client and parent token budgets. | Admission accounting excludes network overhead. |
| Networking | Two pairs of NetBSD rump stacks exchanged eight-byte messages. A backend failure triggered one automatic re-exec. Losing the owner required a new launcher. | One Linux host and a private shared-memory network. |
| Linux driver reuse | The Genode USB serial component linked on x86-64 with four driver families. | No guest runtime result in this version. |

At 64 continuously competing clients and a parent limit of 128 bytes per second, fixed order and a rotating cursor each admitted 64 requests. Fixed order gave one client 24 and another zero. Advancing after successful admission gave each client one. At 48 bytes per second some still received none.

### Reproduction

From the experiments directory on Linux with Python 3.12 and devpts, run

```sh
python3 -m unittest -v
python3 rate_matrix.py
python3 lifecycle_matrix.py
python3 process_matrix.py
```

The CSV generators replace their own output. The separate rump test needs a compatible POSIX rump build under experiments/rump. Run bash build6.sh and then python3 run_network.py. The experiment starts and terminates its own processes.

Record failures, untested assumptions and changes to the comparison workload alongside each new result.

### Build provenance

For the Linux-hosted rump experiment the build used [buildrump.sh](https://github.com/rumpkernel/buildrump.sh) at `6cccd464a9675ce19eaca569b1c9c2837492038c` with [src-netbsd](https://github.com/rumpkernel/src-netbsd) at `82f3a6905f6a3a65ceb3a21046de62437f61e7dd`. The host compiler used GNU C11 and `-fcommon`. The legacy build needed `MKWERROR=no` and `-Wno-error`. The dynamic library version gave a symbol-table diagnostic. The successful experiment linked the rump components statically. The earlier rump_smoke.sh is a separate NetBSD-only test proposal.

The Genode experiment used [Genode](https://github.com/genodelabs/genode) at `0f275e7afaab44e9a45cecd0eac0b88691278477`, the 25.05 toolchain and the 6.18.19 Linux port. Target was driver/usb_serial for x86-64 PC with NOVA. Linux drivers and build dependencies are external to this repository.

## 0.7 · Surviving peers, sockets and hierarchical scheduling

### Replacement

Three owners ran as separate Linux processes under the same trusted account. B and C were enrolled to reconstruct A. With A suspended for 700 ms, neither peer replaced it. After forced termination, B acquired the released lock and the replacement answered the discovery query after 354 ms in one run. This is a single observation, not a latency guarantee. C did not start a duplicate. A retained its logical identity and request receipts, and its remaining budget still prevented early admission. The second forced loss exhausted the single recovery credit.

The credit is spent before launch. If a peer dies between recording that debit and starting the replacement, an operator must reconcile the attempt. This experiment assumes a shared local filesystem, a trusted enrollment file and one boot. The lock is not a distributed consensus protocol.

### Socket service

Each instance of Stack manages a separate NetBSD rump worker connected to a private shared-memory network. The test used two addresses in the documentation range, with explicit endpoint permissions. A TCP client transferred 4,096 binary bytes, half-closed its write side and received a reply. An endpoint outside the application policy and an invalidated handle were rejected. Connected UDP carried 60 scheduled datagrams and a return message. No host NIC was required.

The Python API is synchronous. Use open, bind, listen, connect, accept, send, receive, shutdown_write and close. Stream calls can complete partially. A timeout disposes of the worker, invalidating its handles. This API is for cooperating code. The endpoint checks do not sandbox a process able to invoke the underlying helper. A recovered owner does not migrate existing connections.

### Fairness

In [the live trial](../experiments/socket_trial.py), group A received one share and B received two. Equal-weight A clients each sent 10 UDP datagrams. B's only client sent 40. Each datagram was 32 payload bytes.

An earlier implementation failed with continuously replenished queues. It treated a momentarily empty queue as a new arrival and advanced its position too far. The fix computes the service floor before removing the packet. The [12-case regression](../experiments/fair_matrix.csv) covers three packet-size mixes at four rates. Across 10,000 ticks per case it checks total admission and weighted byte discrepancies within packet-size bounds. Rate meters persist in SQLite. Pending work and virtual scheduling positions are currently volatile.

### Repeat the experiments

From experiments, run python3 fair_matrix.py for the simulated comparison. With the same compatible rump build as 0.6 and a Linux host with pidfd support, run the following in a disposable workspace.

```sh
bash build6.sh
python3 peer_trial.py
bash build_transport.sh
python3 socket_trial.py
```

The peer trial deliberately pauses and kills the private owners it launches. The socket trial creates an isolated bus. Neither experiment requires privileged execution.

### Genode on NOVA under QEMU

The PC x86-64 usb_serial scenario at Genode revision 0f275e7afaab44e9a45cecd0eac0b88691278477 ran twice under QEMU 7.2.22 with software emulation. The guest detected an FT232B via xHCI and ftdi_sio attached it to ttyUSB0. Each boot produced 5,930 bytes on the UART and 6,963 bytes on the distinct USB serial backend. Both contained the attachment message. The first USB capture included timestamped Genode log records. The experiment stops a continuously running guest by timeout after 40 or 25 seconds. Exit 124 records that stop.

For a corresponding PC/NOVA build with the Linux driver components, build the usb_serial scenario with make KERNEL=nova BOARD=pc run/usb_serial in the configured build directory. The lab used a local toolchain, interpreter paths adjusted for local dependencies and networking disabled. The automatic launch collided on serial0. Run the resulting ISO directly with independent capture files in a fresh directory, setting ISO to its path.

```sh
timeout -k 3 40 qemu-system-x86_64 -display none -accel tcg -nic none \
  -monitor none -serial file:uart.log -chardev file,id=trial,path=usb.log \
  -device nec-usb-xhci,id=xhci -device usb-serial,chardev=trial,bus=xhci.0 \
  -m 800 -cdrom "$ISO" -machine q35 -cpu max -no-reboot
grep -H 'attached to ttyUSB0' uart.log usb.log
wc -c uart.log usb.log
```

The lab ISO SHA-256 was 36c3429de04d871c65e3d1e51e337aac442fd5553fcc0409cdd90183a70f12bf. Byte counts can vary with timing. This demonstrates output through an emulated USB device. Physical hardware, input, MAD access control and driver replacement remain untested in this guest.

## 0.8 · Reconstruction across hosts, persistent scheduling and USB input

### Two hosts and one resource per trial

[peer_pair.py](../experiments/peer_pair.py) runs a synthetic byte reversal service between two Linux hosts over an existing private tunnel. The worker and the durable result store start on opposite hosts. The surviving peer owns the queue and the only result store. The worker can propose a result but cannot commit directly. After a disconnect or a missed reply, the survivor advances the generation and consumes one credit in a single conditional update. It reopens the scheduler and starts a fresh local worker process. A repeated dispatch ID recovers the in-flight packet without a second debit.

| Surviving host | Injected fault | First replacement commit after detection | Original / replacement commits | Late result |
| --- | --- | --- | --- | --- |
| A | Worker exits | 45 ms | 7 / 53 | None |
| A | Worker delays 3 s | 45 ms | 7 / 53 | Rejected |
| B | Worker exits | 121 ms | 7 / 53 | None |
| B | Worker delays 3 s | 166 ms | 7 / 53 | Rejected |

Each run committed 60 distinct results with 10, 10 and 40 packets by client. Each timing is a single observation excluding failure detection. The silent worker test waits 1.5 seconds for the start of a reply. The fixture also validates proposed results against the local reference function. Only the SQLite effect is fenced. Other side effects would need their own enforcement. The experiment keeps the resource host alive and tests both placements separately. It does not replicate the store, reboot either machine, migrate live sockets or protect against loss of both peers.

For replication, use two trusted hosts on a private link with TCP access to a temporary high port. Put the experiments directory on both. Supply the same fresh private PAIR_TOKEN environment variable to both processes. Use a protected transport since the fixture sends that token over the link. Set OWNER and WORKER to their private addresses. Start the following on the survivor.

```sh
python3 peer_pair.py survive "$OWNER" "$WORKER" 45682
```

On the other machine run these two independent invocations within the listener window. Exit 23 is the deliberately interrupted first worker.

```sh
python3 peer_pair.py remote "$OWNER" 45682 || test "$?" = 23
python3 peer_pair.py remote "$OWNER" 45682
```

Exchange roles and use a fresh port and token for the reverse placement. Both trial databases are disposable.

### Persistent fair scheduling

[Durable](../experiments/durable.py) uses one SQLite file per hierarchy. It records binary payloads, FIFO order, rational service positions, group and root floors, rate meters and operation receipts. A transaction covers selection, debit, dequeue and receipt. A repeated operation ID with identical arguments replays its answer, including an empty poll. Conflicting requests and changed configurations are rejected. A new poll needs a new ID. A receipt shows admission only. External delivery still requires agreement with the recipient.

The [restart comparison](../experiments/restart_matrix.csv) varies the restart interval over 120 admissions. Reopening after every admission while retaining only meters and recreating the same backlog gave 120, 0, 0. Restoring full state gave 20, 20, 80. All 11 full-state rows, including the control, reproduced every decision. At interval three the meters-only run gave 40, 0, 80 even though both parent groups received exactly their intended shares.

[Tests](../experiments/test_durable.py) compare 200 mixed-size polls with a continuously running scheduler, including balances and replay after each reopen. Abrupt child exits test rollback before commit and recovery after commit. All 44 unit tests passed. Run python3 -m unittest -v, python3 fair_matrix.py and python3 restart_matrix.py from experiments on Linux with Python 3.12. Keep assertions enabled.

The current implementation rewrites a small queue snapshot per change and retains receipts indefinitely. No throughput or storage bound is claimed. The budget clock deliberately holds across a host boot change pending reconciliation. This is persistence across process restarts on the same boot.

### Raw bidirectional Genode USB serial

The previous scenario sent a log to the host. This one connects guest stdin and stdout to the terminal crosslink. A random newline-terminated challenge first returned a carriage return in place of the expected final byte. Raw VFS configuration alone still failed. The USB serial compatibility layer also needed input and output termios flags cleared in this disposable guest.

Use the same Genode revision, prepared PC depot and toolchain as in 0.7. In a disposable checkout with local driver builds and automatic depot refresh disabled, run the following with GENODE and BUILD set to the source and build directories. The preparation script modifies the checkout. Its generated scenario and driver source were compared byte for byte with the files used in the lab.

```sh
python3 genode_prepare.py "$GENODE"
make -C "$BUILD" KERNEL=nova BOARD=pc run/mad_echo
python3 genode_echo.py "$BUILD/var/run/mad_echo.iso"
```

[Preparation](../experiments/genode_prepare.py) and [host harness](../experiments/genode_echo.py) use QEMU software emulation, no guest NIC and a private Unix socket for the emulated USB serial backend. A separate UART confirms attachment. Three fresh boots each returned a 21-byte challenge, bytes 0 through 255 and 1,024 random bytes exactly. The ISO SHA-256 was 18c96a20b138d6ba33f213bc7bacfcd6eda8f02824773cbc32b639f273cb9af5. These are sequential round trips. Concurrent full-duplex traffic, sustained throughput, hardware and hot unplug remain open.
