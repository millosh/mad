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

## 0.9 · Replication, guest loss, reboot and driver replacement

See the [M0 recovery contract](recovery-contract.md) for the decision rules and assumptions. These runs took place in disposable guests on one physical host. No infrastructure machine was powered off.

### Remove the host that owned the original queue

Three Linux guests had independent ext4 disks and two private links implemented with socket pairs. A and B chose a checkpoint. The [host harness](../experiments/vm_trial.py) then killed A and unlinked its disk. It never supplied application state to B or C. B detected the missing peer, tested that a lone vote failed, and recovered the accepted checkpoint with C, which initially had no votes. The [guest program](../experiments/vm_node.py) checked all prior results against their original dispatch receipts and continued the deterministic byte reversal workload.

| Failure after | Restored counts x, y, z | Further results | Final counts | Guest B reboot |
| ---: | --- | ---: | --- | --- |
| 7 | 2, 1, 4 | 53 | 10, 10, 40 | Passed |
| 29 | 5, 5, 19 | 31 | 10, 10, 40 | Passed |
| 59 | 10, 10, 39 | 1 | 10, 10, 40 | Passed |

B and C chose the 60-result snapshot. B rebooted its Linux kernel with its original disk, checked a changed boot ID, recovered the chosen snapshot with C and compared it to the local disk state. In all cases the next admission was x. The remaining parent credit went from 63,616 to 63,584 bytes, exactly one 32-byte debit. The pair chose a third snapshot including that admission. The workload uses a fixed scheduling tick for an exact comparison independent of emulation speed.

The [three-voter implementation](../experiments/quorum.py) persists promises and values. A fixed successor initiates recovery. The fixture tests failure at checkpoint boundaries. Arbitrary multi-writer traffic, permanent loss of two voters, physical host independence, disk corruption, membership repair and externally visible non-idempotent effects remain outside this result.

For replication use a disposable experiments directory on Debian 12 amd64 with a readable running kernel and its matching uncompressed modules. The lab used Linux 6.1.0-31-amd64, Python 3.11, BusyBox, cpio, gzip, kmod, e2fsprogs and QEMU 7.2.22 with software emulation. Run bash vm_build.sh and then python3 vm_trial.py without privileges. The [build script](../experiments/vm_build.sh) packages the local interpreter, libraries and kernel modules. Keep the initramfs local. Each run creates temporary guest disks and removes them. Use normal Python with assertions enabled.

### Short uptimes can discard earned credit

At 128 bytes per second a 32-byte packet takes 250 ms to fund from zero. The [simulation](../experiments/reboot_matrix.py) makes one final attempt per uptime and simulates a boot change before the next interval. When a rejected attempt leaves the old balance unchanged, twenty intervals of 100 ms admit zero packets. Calling Durable.checkpoint at the end of each interval records fractional refill and admits six packets in the same trace. Both policies admit twenty at 250 ms. These [14 rows](../experiments/reboot_matrix.csv) model boot changes. Only the separate three-guest trials rebooted a kernel.

Run python3 reboot_matrix.py and python3 -m unittest -v from experiments. All 50 tests passed, including all nine ordered pairs of two-voter majorities, stale proposals, failed votes, boot transitions, partial refill and backward clock rejection. The earlier fairness and restart datasets regenerated unchanged.

### Replace a Genode driver without rebooting the guest

Start from the prepared Genode echo checkout in 0.8. [Generate the supervisor](../experiments/genode_swap.py) and run the [two-instance trial](../experiments/swap_trial.py).

```sh
python3 genode_swap.py "$GENODE"
make -C "$BUILD" KERNEL=nova BOARD=pc run/mad_swap
python3 swap_trial.py "$BUILD/var/run/mad_swap.iso"
```

The supervisor changes its configuration after 16 seconds. The same guest, original host socket, terminal crosslink and echo application remain. The two named instances use the same driver binary. A first attempt to send immediately at the second attachment timed out. The final fixture waits four seconds after that event before testing the path. The delay is an experimental setting, with no readiness guarantee.

Three consecutive trials each observed one attachment per instance and exact echoes of 21, 256 and 1,024 bytes before replacement and 512, 256 and 1,024 bytes afterward. The guest ISO SHA-256 was 76ed9f8ebf9a33a8ad008c005d3ede42da5544bbaa9fcc75d8c6c13b2ec638aa. This is a scheduled replacement with an idle interval, using an emulated FTDI device. The experiment does not measure recovery after an unexpected driver crash or loss of in-flight bytes.

## 0.10 · Live voter replacement and driver crash recovery

### Election and replacement on three Linux hosts

Six rounds used three separate Linux machines over a pre-existing private tunnel. A, B and C are site labels. Only a disposable voter subprocess was killed in each round. Each host retained a launcher capable of starting a new process. The earlier whole-guest failure test and this three-host membership test exercise different failure boundaries.

| Round | Voter stopped | Completed results | Recovery leader | Remaining results |
| ---: | --- | ---: | --- | ---: |
| 1 | A | 7 | C | 53 |
| 2 | B | 29 | C | 31 |
| 3 | C | 59 | B | 1 |
| 4 | A | 59 | B | 1 |
| 5 | B | 7 | C | 53 |
| 6 | C | 29 | B | 31 |

Every run finished with 10, 10 and 40 packets by leaf and three matching copies. Old-epoch work and premature votes were rejected. Each fresh voter participated in a required two-vote decision. For the same failed position A, two different peers led recovery. A did not win an election in these six live runs. The observations do not establish statistical fairness among candidates.

See the [contract](recovery-contract.md), [implementation](../experiments/mesh_trial.py) and [observed rows](../experiments/mesh_results.csv). The initial checkpoint and replacement installation both require all three hosts to be available. The old decision requires only the two survivors. No real host was shut down in this trial.

To reproduce, use matching copies of experiments on three trusted hosts with Python 3.11 or later. Use an isolated private network, fresh private MAD_TRIAL_TOKEN shared only within the trial, and six consecutive free TCP ports reachable only by those peers. The test sends that token over the existing protected link. Each host must have a different address. Set SITE to A, B or C on the corresponding machine, and use identical address order and base port on all three. Start the following on each host within the initial 100-second window.

```sh
python3 mesh_trial.py "$SITE" "$PORT" "$ADDRESS_A" "$ADDRESS_B" "$ADDRESS_C"
```

Use normal Python with assertions enabled. The test opens temporary listeners, generates synthetic input and removes its temporary databases on exit. Each round starts a new cohort. This is a bounded experiment with one replacement per cohort. No software installation or privileged access is needed on the three machines. Run python3 -m unittest -v locally for the regression suite. All 53 tests passed.

The [membership enumeration](../experiments/transition_matrix.py) computes disjoint old and new majority pairs. It cross-checks the formula by direct enumeration through nine voters. With three voters, replacing one produces two disjoint pairs out of nine possible pairs. The [40-row dataset](../experiments/transition_matrix.csv) covers odd sizes from three through eleven. Counts describe possible choices, not measured failure probabilities.

### Two consecutive driver crashes per guest

Use a separate disposable copy of the prepared 0.8 Genode PC echo tree. The [fault injector](../experiments/genode_crash.py) modifies the lab USB serial driver source. Do not install that binary outside the test guest. Build with the same local driver configuration and prepared depot as in 0.8.

```sh
python3 genode_crash.py "$GENODE"
make -C "$BUILD" KERNEL=nova BOARD=pc run/mad_crash
python3 crash_trial.py "$BUILD/var/run/mad_crash.iso"
```

The first configuration requested a timer from the top-level parent, which refused the session. The working configuration places the heartbeat monitor in a nested init with a route to the existing timer. Unlike the scheduled change in 0.9, this configuration has no timed transition to another driver.

Each driver instance deliberately raises an invalid-instruction exception after receiving 1,302 bytes. The [harness](../experiments/crash_trial.py) checks the UART fault and attachment evidence and keeps the same guest and USB socket open. It verifies 1,301 bytes before the first fault and 1,280 bytes after each restart. It supplies the remaining bytes to trigger the next fault separately.

Three boots each survived two consecutive crashes. From sending the triggering input, the harness observed reattachment in 2,506–2,707 ms and verified the complete fresh echoes in 6,520–6,721 ms. The latter interval includes an intentional four-second wait. The [six observations](../experiments/crash_results.csv) are host timings under software emulation. They are not minimum outage measurements. The ISO SHA-256 was fca62eb12b6672aebcb85a2c2322f90945be1a0e49118e1430a42971a087ac62.

The experiment exercises Genode's existing heartbeat supervision with an instrumented driver on an emulated FTDI device. We have not established safe replay of interrupted writes, recovery of physical hardware or recovery of the controller itself.

## 0.11 · Interrupted handoff, membership changes and uncertain writes

### Live recovery on three Linux hosts

The [trial](../experiments/epoch_trial.py) ran over an existing private network. A, B and C name hosts and their starting voters. The [contract](recovery-contract.md) describes the two quorum checks and the distinction between staging and activation.

First C persisted an unchosen one-result proposal. The test blocked replication traffic between C and its peers. C could not authorize its own proposal. A and B chose seven results. After healing, B and C recovered the chosen value in a later ballot and reconciled all three journals.

A then proposed a checkpoint with 29 results and a contraction to B and C. Once the old membership chose the proposal, the coordinator process exited with code 73 at the indicated point. The test runner discarded its working directory. Neither a launcher nor application state from A participated in recovery.

| Staged copies at exit | Active copies in new membership | Elected | Final counts x, y, z |
| ---: | ---: | --- | --- |
| 0 | 0 | C | 10, 10, 40 |
| 1 | 0 | B | 10, 10, 40 |
| 2 | 0 | C | 10, 10, 40 |

In each [run](../experiments/epoch_results.csv) the survivors recovered the original proposal, repeated installation and spawned D directly on the elected host. The group expanded to B, C and D at 45 results. The pair on the same machine could not authorize a decision. D and the peer on the other machine chose the contraction to B and C at 60 results. The two remaining copies matched, and D could not vote in the new epoch. The failed host was never powered off. The extra voter was a separate process sharing a surviving host.

Use three trusted sites with Python 3.11 or later, a fresh shared MAD_TRIAL_TOKEN sent through a protected channel, and private connectivity to a base port and the following port. Use only a trusted network. The token is sent inside the private transport. Assign ROLE as A, B or C, provide the three private IPv4 addresses in the same order and set CUT to 0, 1 or 2. In separate temporary work directories start all three within 100 seconds.

```sh
python3 /path/to/experiments/epoch_trial.py "$ROLE" "$PORT" "$CUT" "$A" "$B" "$C"
```

A exits abruptly by design. Remove its disposable work directory after the exit. B and C should finish with code zero. Use a fresh port pair, token and work directory for each independent run. Leave Python assertions enabled. Election results may vary.

### Deterministic replay of partial installations

The [matrix](../experiments/handoff_matrix.csv) enumerates old acceptance quorums, staged subsets and reachable identities. ABC initially occupy three hosts. The new site string gives the host for each voter in order. Reachability is by process, so a process can be stopped even when a neighbor on its machine remains available.

| New voters | Sites | Resumed | Held |
| --- | --- | ---: | ---: |
| BC | BC | 32 | 96 |
| BCD | BCD | 192 | 320 |
| BCD | BCB | 160 | 352 |
| ABCD | ABCD | 320 | 704 |

All 2,176 outcomes matched the old-and-new quorum condition. The test also checks idempotent reinstallation and that incomplete stages remain inactive. Run python3 handoff_matrix.py and python3 -m unittest -v in experiments. All 58 unit tests passed. The enumeration assigns no probability to a particular failure.

### Interrupted frames through the Genode guest

Run python3 interrupted_trial.py with the disposable instrumented mad_crash ISO from 0.10. The [harness](../experiments/interrupted_trial.py) uses the same heartbeat supervisor, emulated FTDI device and Unix socket throughout a boot.

1. A 789-byte probe and the first 512 bytes of a 1,024-byte frame crossed the guest. The next byte triggered the driver trap. The receiver had no committed application effect.
2. After reattachment a fresh probe confirmed the path. Replaying the complete frame with the original ID applied one 1,012-byte payload to the receiver counter.
3. The harness withheld the application receipt, triggered a second driver crash and reopened the receiver database. Repeating the whole command returned duplicate. The counter remained 1,012.

All three boots returned the same pair of outcomes. The harness observed two driver exceptions and two reattachments per boot. The local regression separately checks all 45 prefix lengths of a smaller 44-byte frame, including a complete frame followed by a lost receipt. The protected effect is the receiving SQLite transaction. Repeating an arbitrary physical device command remains unsafe without comparable support.

## 0.12 · Signed recovery, discovery and scaling

### Three-site simultaneous process loss

Three Linux hosts started with separate old keys and one referral each. The [fixture](../experiments/live12.py) automatically discovered the other endpoints, checked invitations and obtained fresh proof of possession from each new voter. All three old voters sealed the same checkpoint after seven results. The fixture placed one complete package with successor B. C had no local package.

At a common scheduled deadline, the three old voter processes and successor A exited. The surviving processes checked that those four endpoints no longer answered before activating. C fetched B's copy. B and C independently verified the old decision, persisted the checkpoint, exchanged installation receipts and checked a new majority. Neither required a live old voter. Both produced matching 60-result histories with 10, 10 and 40 admissions by client.

Each survivor started eight worker processes over the run and retired all eight. Its active counts were 4, 4, 0, 1, 1, 4, 4, 4, 4, 4, 0. The zero at tick two forced a complete worker loss. A temporary memory ceiling then limited the pool to one process. The hosts stayed up. The scheduled exits do not measure exact synchronization or demonstrate survival of a physical majority outage.

For a disposable local reproduction on Linux with Python 3.11 or later, OpenSSL 3 and free loopback ports 46500 and 46501, run python3 local12.py 46500 from experiments. The [loopback runner](../experiments/local12.py) provisions temporary anchors and removes the keys. The distributed trial used the same program and separate protected links. To repeat on trusted isolated hosts, provision each temporary working directory with its own old.pem Ed25519 key, a matching common root.json constructed as in local12.py, and a fresh private MAD_TRIAL_TOKEN. Use one fresh run directory per trial. Start python3 /path/to/experiments/live12.py start SITE LOCAL_IP SEED_IP BASE_PORT at each site, replacing placeholders and linking A to B, B to C and C to A. Do not expose the fixture to public traffic. The shared token travels inside the protected link. Remove the disposable private keys and working directories afterward.

### Simultaneous failure model

The [enumeration](../experiments/failure12.py) crosses four possible old signer majorities with eight placements of a complete certificate and eight reachable subsets for each generation. These are [2,048 logical cases](../experiments/failure12.csv). The model evaluates prerequisites. Separate tests execute all nine pairings of minimal old and new signing majorities with real signatures.

| Recovery prerequisite met | Cases |
| --- | ---: |
| Both live-old and certificate rules | 400 |
| Certificate rule alone | 400 |
| Live-old rule alone | 112 |
| Neither | 1,136 |

The 400 certificate-only cases require a surviving new majority and a reachable holder of the complete package. In the 112 live-only cases the old majority could still be queried, but the portable package is absent from live successors. The model compares alternatives. It does not automatically fall back to creating another decision. When the two generations lose the same sites there are zero certificate-only cases.

### Scaling under resource limits

The [32 simulations](../experiments/scaling.csv) compare fixed and elastic pools at four nominal population sizes over 120 ticks. Each size sets a pool limit of max(2, floor(size/10)) and determines synthetic demand. The largest simulation therefore models up to 1,000 workers, without launching 10,000 processes. A worker can complete two items per tick. Waiting items expire at ten ticks. The 95th percentile covers completed items only. Denied slot-ticks count excess requests for capacity and may count repeated demands.

| Largest burst workload | Fixed | Elastic |
| --- | ---: | ---: |
| Completed | 77,500 | 77,500 |
| Expired | 0 | 0 |
| Worker-ticks | 120,000 | 40,750 |
| Worker starts | 1,000 | 2,000 |

Across all 16 paired traces the two policies completed and expired the same numbers and had the same 95th percentile waiting time. Elastic allocation used fewer worker-ticks. At the largest size the memory-pressure trace expired 7,500 requests and the loss trace expired 12,000 under both policies. Scaling cannot make absent capacity available. Startup time and cost are excluded from the discrete model.

Run python3 failure12.py, python3 scale12.py and python3 -m unittest -v from experiments with normal Python assertions. All 65 tests passed. The suite includes altered checkpoints, expired invitations and incorrect proofs, duplicate signer attempts, conflicting decisions across restart, failures of either quorum and hard resource reductions.

## 0.13 · Membership history, resource markets, portable modules and shared failures

See the [contract](recovery-contract.md) for assumptions. The following experiments exercise separate properties.

### Four membership transitions and two providers

The [ancestry verifier](../experiments/ancestry.py) started from a pinned root, learned two generations, reopened its database and continued to generation four. Tests rejected omitted, repeated, modified and stale generations. A valid alternative subset of signatures on the same decisions gave the same final root.

The [discovery trial](../experiments/beacon_trial.py) ran independently on three Linux hosts. Each buyer discovered two local seller processes via multicast without a list of service addresses. The test did not multicast across hosts. Each provider was already a member of the verified group.

| Buyer action | Decision | Credits available |
| --- | --- | ---: |
| Start | No reservations | 15 |
| One slot for two ticks at 2 | Granted, response lost and recovered after wallet restart | 11 |
| Request another slot from the occupied seller | Refused, reservation released | 11 |
| One slot for two ticks at 5 from the other seller | Granted | 1 |

Both providers returned a verified signed result for a job under their lease on each host. The [market tests](../experiments/test_mad13.py) also cover a second distinct job beyond capacity, expired leases, conflicting bid IDs, altered prices and replies, and a second reservation exceeding the remaining budget. Prices are posted by the sellers and the buyer chooses the cheapest eligible offer in this workload.

### Native Python and Firefox

A [native test harness](../experiments/portable.py) and a [worker interpreter](../experiments/portable_worker.js) ran a four-step module under Linux and Firefox 158.0. Each step computes (13x + 17) modulo 256. The first native process exited before Firefox started. A worker spawned a nested worker and the browser returned the module state to a fresh native process. The harness checked the returned state against the expected trajectory. The [three traces](../experiments/portability.csv) record the starting and derived intermediate values and final results. All three exhausted exactly four steps. These are different execution environments on one OS. Windows, Android, standalone hardware and migration of native binaries were not tested.

### Two correlated guest losses

The [guest harness](../experiments/domain_trial.py) created five Linux VMs under QEMU software emulation, each with a separate disposable ext4 disk. A, B and D accepted a checkpoint after 29 results. The harness killed A and D together and removed both disks. B was the only remaining member of the original accepting majority. B, C and E recovered the chosen snapshot with counts 5, 5 and 19 and completed the remaining 31 operations. Final counts were 10, 10 and 40.

A separate run removed A, D and E. B still held data, but B and C could not form a majority and stopped. These [guest results](../experiments/domain_results.csv) demonstrate correlated VM and disk loss on a single physical host. No real power feed, rack or network uplink was interrupted.

### Modeled physical dependencies

The [enumerator](../experiments/fault_domains.py) maps each voter to a power feed P, rack R and uplink W. A failure removes every dependent voter. Both layouts use the same universe of twelve labels, including labels unused in one layout. Moving B from P1/R2/W2 to P4/R2/W4 changed the following counts.

| Layout | One fault resumed | Two faults resumed |
| --- | ---: | ---: |
| Shared | 11 of 12 | 38 of 66 |
| Spread | 12 of 12 | 39 of 66 |

The [156 rows](../experiments/fault_domains.csv) include six fault sets helped by the move and four harmed. The occurrence probabilities are unknown. A two-label failure can represent one common cause or two independent events. The simulation tests reachability of a quorum and replay of its chosen value.

### Reproduction

Use Python 3.11 or later on Linux with assertions enabled and OpenSSL 3. From experiments run python3 -m unittest -v, python3 beacon_trial.py and python3 fault_domains.py. All 72 unit tests passed. The multicast test needs local IPv4 multicast. Run python3 portable.py with Firefox on PATH. It creates a temporary headless profile and a private loopback origin.

For the guest runs use the Debian 12 setup documented under 0.9 with room for five 320 MiB guests. Run bash domain_build.sh followed by python3 domain_trial.py from a disposable experiments directory. Keep the locally built initramfs private. The harness deliberately destroys only the guest disks it creates.

## 0.14 · Routed discovery, resilient purchases and changing implementations

### One buyer and three remote networks

Five Linux guests used QEMU socket pairs with no external network. A sent a signed challenge to B. B forwarded it by local broadcast on three separate IPv4 /30 links and routed the replies. A knew the trust keys and the site map. It learned the service endpoints from the replies. The extra A–D link carried no service traffic. Each guest booted with its own temporary private key.

| Seller | Price per tick | Dependencies for service |
| --- | ---: | --- |
| C | 2 | west, gateway |
| D | 3 | west, gateway |
| E | 5 | east, gateway |

The [buyer](../experiments/routed.py) discovered all three sellers. For two ticks and one slot per seller, the cheapest pair C+D cost 10. Requiring coverage of either site loss selected C+E for 14. Adding a gateway outage made the problem infeasible. These are policy checks on the same offers. Only C+E was purchased. Both returned verified outputs on tick one. The harness then terminated C and D. A timed out on C and verified E's output on tick two. The test uses pure jobs, scripted logical time and one gateway. The provider takes the invocation tick from the cooperative fixture. There is no external clock or adversarial network qualification.

The [price test](../experiments/test_mad14.py) checks 125 price triples against 20 budgets. Exactly one seller from each site is necessary and sufficient in that model. The selected charge must equal twice the sum of the cheaper west price and the east price whenever affordable.

### Evolution and cross-OS reproduction

The [selection trace](../experiments/evolution.json) starts with repeated addition costing 13 modeled operations. Multiply plus add costs the posted multiply price plus one. At prices 2, 20, 2 and 2, selected modes were 1, 0, 0 and 1. The third probe deliberately failed. These prices are synthetic. The search also rejected two altered functions, broader rights, a schema change and a charge change in every round.

A separate [target trial](../experiments/cross_os.py) checked the existing and proposed implementation on Genode/NOVA through emulated USB serial. The Linux reference and Genode C++ component agreed on 2,560 frames across 256 inputs, five generation positions and two modes. The low-price candidate passed and ran the following chains.

| Seed | Linux child | Genode | Linux child | Genode |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 17 | 238 | 39 | 12 |
| 1 | 30 | 151 | 188 | 157 |
| 127 | 132 | 197 | 18 | 251 |
| 255 | 4 | 69 | 146 | 123 |

All four fifth steps were refused. Each Linux step used a fresh process. Genode used a resident interpreter for successive descriptions. The host transported frames and controlled the trial. The experiment demonstrates propagation of bounded state and behavior across operating systems. Independent boot, arbitrary binary migration and autonomous deployment remain open.

### Two lost disks and a disconnected survivor

In two [combined trials](../experiments/combined_trial.py), A, B and D first accepted 29 completed jobs. The harness disconnected E's virtual NIC and destroyed guests A and D and their disks. B and C could not commit on ballot two. Restoring only E's link let B, C and E recover on ballot three. Counts went from (5, 5, 19) to (10, 10, 40) in both runs. All guests shared one physical host. The two loss experiments used separate runs.

### Reproduction

Run from a disposable experiments checkout on Debian 12 with the 0.13 guest prerequisites, OpenSSL 3 and Python assertions enabled. Keep all generated images private and discard them afterward. The routed images contain lab signing keys.

```sh
python3 -m unittest -q
python3 evolution.py
bash route_build.sh
python3 route_trial.py
bash domain_build.sh
python3 combined_trial.py
```

All 77 unit tests passed. For the cross-OS trial, export GENODE and BUILD pointing at the prepared 0.8 raw serial echo source and build trees in a disposable checkout. Run the following commands once in that copy.

```sh
bash genode14/build.sh
python3 cross_os.py "$BUILD/var/run/mad_child.iso"
```

Tested ISO SHA-256 was c26771fa195237ad7bf092fc6f716eed0f9bb1291de124e08d307e46ec33aef3. Build timestamps and local inputs may differ.

## 0.15 · Independent routes, off-site replay and human attention

### Cold discovery after losing either relay

The [dual network](../experiments/dual.py) links A to B and D. Each relay has separate private links to C and E. No guest has an external NIC. B and D broadcast the buyer's signed query on their respective downstream links. The fixture expects both test identities on a path, including the negative control E. An absent E could therefore delay this test even if C is available. The service checks use pure affine computations and are independent of 0.14 payment settlement.

| Relay terminated | Initial results via B and D | Cached result | Fresh request after clearing the buyer cache |
| --- | --- | --- | --- |
| B | 108 and 108 | 121 via D | 134 via D |
| D | 108 and 108 | 121 via B | 134 via B |

C offered modes 0 and 1. The first query preferred 1 and both peers selected it. The fresh query permitted only mode 0 and again asked both relays. E offered a different schema or a different permission and received no invocation. The [negative tests](../experiments/test_mad15.py) cover a replayed nonce, the wrong path, a signed lower preference, a boolean in place of an integer and a changed charge.

### Three hosts across two sites

Two hosts at the originating site and a remote host exchanged a synthetic queue over a private network. A saved 29 outputs. B restored and checked them. Both endorsed a bounded continuation. C recorded the package locally. A and B closed their endpoints and their test processes exited successfully. C observed both endpoints unreachable and replaced its Python process image. With only its local files it verified the two endorsements, refused a new minority write and completed 31 pure jobs. Counts changed from (5, 5, 19) to (10, 10, 40). The output digest for this run was dfeadcbbfffd324e1fad45e335c861e39529e686c3995415a2ffec59ba33020c. New runs use fresh random inputs.

The test exercised actual hosts across sites and deliberate service withdrawal. It did not cut site power, disconnect the underlying network or cold boot a machine. The source closed after handoff. Loss before staging, independently verified infrastructure diversity and restoration of general write availability remain open.

### Populations and human review

The [model](../experiments/population15.py) replays each of [192 cases](../experiments/attention.csv) twice. There are four populations, four policies, three review capacities and two switches for absence and partition. Groups contain up to 100 modules. Every member reports each of six events. Repairs arrive at ticks 0, 12 and 24. Expansion requests arrive at 6, 16 and 30. Each group needs one decision per event. Prompts expire before service at age 12. The first-in, first-out queue has 1, 2 or 4 reviews per tick. When enabled, absence covers ticks 6 through 13 and the partition covers 6 through 17. Waiting is counted per affected module and event, capped at the deadline.

At 1,000 modules, one review per tick and both disruptions enabled, 6,000 reports represented 60 incidents.

| Policy | Prompts | Reviews | Duplicate reviews | Prior grants applied | Unresolved incidents | Module wait ticks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One prompt per report | 6,000 | 34 | 28 | 0 | 54 | 68,000 |
| Group within each partition | 90 | 34 | 7 | 0 | 33 | 58,200 |
| Also preauthorize repair | 50 | 24 | 7 | 30 | 13 | 24,900 |
| Also merge at the inbox | 30 | 24 | 0 | 30 | 6 | 22,000 |

At 10,000 modules even the last policy with four reviews per tick left 196 of 600 incidents unresolved. The model assumes equal review cost and a shared inbox for the last policy. No human subjects, measured minutes or actual approval requests were involved. The trace hash covers prompts, grants and reviews. The replay check also compares all reported counters.

### Reproduction

Use disposable directories, Python 3.11 or later with assertions enabled and OpenSSL 3. All 81 tests passed. The two-relay experiment uses the same Debian 12 QEMU prerequisites as 0.14. Keep the guest images private.

```sh
python3 -m unittest -q
python3 population15.py
bash dual_build.sh
python3 dual_trial.py
```

For the separate site trial run the following once from a fresh private copy of experiments. Supply three distinct private addresses and an unused port. The setup generates temporary credentials locally.

```sh
python3 site_setup.py "$IP_A" "$IP_B" "$IP_C" "$PORT"
```

Transfer only each host's corresponding directory over a private channel. Within those directories launch python3 site15.py A, python3 site15.py B and python3 site15.py C on the respective hosts within 135 seconds. B must reach A and C must reach B. Allow C to check both endpoints. Check for successful exits on all three hosts and the remote replay line. Discard the test directories and keys. See the [implementation](../experiments/site15.py) and [limits](recovery-contract.md).

## 0.16 · Delayed objections and interrupted recovery

### How much evidence reaches the reviewer?

The [simulation](../experiments/conflict16.py) replays [432 cases](../experiments/conflict16.csv) twice. One, ten or 100 groups each face a restart decision at ticks 6, 16 and 30. The first witness always reports clear. The second arrives 0, 2, 8 or 12 ticks later and objects on every second, fifth or tenth incident, starting with incident zero. This deliberately asymmetric order tests a late veto. Each decision expires at age 12 before service. Reports arriving earlier in a tick are visible to reviewers in that tick. The reviewer is absent on ticks 6 through 13 and can then inspect one, two or four items per tick. A modeled unsafe approval means that the final pair contains an objection.

Ten groups, capacity two, lag two and one objection in five give 30 decisions and six objections.

| Policy | Reviews | Safe approvals | Unsafe approvals | Explicit holds | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: |
| Keep only the first report | 28 | 22 | 6 | 0 | 2 |
| Review all reports visible when served | 28 | 22 | 1 | 5 | 2 |
| Wait for both reports, review together | 28 | 22 | 0 | 6 | 2 |
| Review separately, require both | 48 | 16 | 0 | 4 | 10 |

The first policy produced unsafe approvals in 108 of 108 configurations. The visible policy did so in 69. Both policies requiring complete evidence had zero under these assumptions. At lag 12, waiting for a complete pair left all decisions unresolved. An expired request is never counted as an explicit hold.

A [second control](../experiments/phase16.csv) rotates the objection position through all five offsets at the same ten groups and two-tick delay. With the visible policy, increasing capacity from two to four raised unsafe approvals from 4 to 14 across five traces. Both totals refer to 30 objections. Waiting for both reports gave zero at both capacities. Reviews have equal synthetic cost even when they cover two reports. These are counts of model decisions, with no measurements of actual people or live restarts.

### Interrupted cross-site transfer

On three hosts across two sites, the receiver exited inside an uncommitted SQLite transaction. The sender also exited, leaving its outbox on disk. On restart, the receiver observed no committed package and held replay. The sender retransmitted. The receiver committed and exited again before sending a receipt. The next attempt recovered that package and returned a signed receipt. Both endpoints recorded the same package digest.

Two fresh replay processes restored 29 outputs and independently reached 60 with counts (10, 10, 40). Both held a new minority write. The two output digests matched 1faa45b2190b2bb4bd597aca7f17ecfaa2b9bcf0e6d48a409e00b26c7ff52be6 in this run. Inputs are random. Only the test processes were interrupted. The harness deliberately starts their successors.

### Reproduction

Run python3 -m unittest -q and python3 conflict16.py from experiments with Python 3.11 or newer, assertions enabled and OpenSSL 3. For the three-host run use a fresh private copy of the 0.15 setup above, substituting site16.py for site15.py in the three launch commands. Keep site_setup.py as the preparation command. Child exit codes 71, 72 and 73 are injected interruptions. All three parent programs must finish successfully. Remove the temporary lab directories afterward.

All 89 unit tests passed. The signed inbox tests include stale displays, contradictory accounts, changed epochs, repeated submissions, a changed receipt target package and a later objection that invalidates the current approval status.

### A missing discovery candidate

The [partial discovery trial](../experiments/partial_trial.py) uses the same 0.15 guest preparation. Run bash dual_build.sh and python3 partial_trial.py in a fresh disposable checkout. This variant accepts the first verified compatible offer per required path. In two runs the harness terminated E together with either B or D after initial service. The surviving route returned 121 using the cached binding. After clearing the buyer cache, a fresh query negotiated mode 0 and returned 134 in both runs. The two surviving routes were D and B respectively. This test addresses loss of an optional candidate and one relay, with C continuously available on the same physical host.

## 0.17 · Changing witnesses, review effort and worker loss

### Membership and authorization

The [review tests](../experiments/test_mad17.py) cover adding, removing and replacing witnesses, carrying an objection across a roster change, revising a report, rejecting stale epochs and approvals, and refusing removal of a silent witness. Two independent database connections race a revision against applying the earlier authorization. Exactly one operation succeeds. The effect is a local marker. The [contract](recovery-contract.md) describes the limits.

### Review effort

The [simulation](../experiments/cognitive17.py) repeats [810 configurations](../experiments/cognitive17.csv) twice. One, ten or 100 groups each request a restart at ticks 6, 16 and 30. An operator has two, four or eight attention units per tick and is absent during ticks 6 through 13. Work carries over across ticks. A decision expires before service at age 12. A clear review waits another two ticks before the effect. Changes at the effect tick take priority. A hold takes effect at review completion.

Initially both reports are clear. After one, four or eight ticks, one incident in five receives an objection from the second witness and another adds two witnesses with fresh clearances. Five offsets rotate these changes. An update resets a queued review in place or cancels a pending effect and puts the revised case back in the queue. After the effect the model only records a late objection. This is a separate timing model with idealized instant evidence delivery at the update tick. It does not run the signed protocol.

The flat model charges one unit per review. Rereading costs one per report plus one or three extra units for disagreement. Reuse preserves at most one unit for the unchanged first account when the second changes. Roster expansion always resets all credit. Reusing reading effort never carries over approval.

Ten groups, four units per tick, four ticks of delay and three units for disagreement gave these totals across five offsets, or 150 incident instances per policy.

| Policy | Units | Discarded units | Completed reviews | Revoked approvals | Applied | Held | Expired | Objections after effect |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Flat | 162 | 12 | 162 | 12 | 126 | 16 | 8 | 14 |
| Reread | 392 | 32 | 141 | 16 | 90 | 21 | 39 | 4 |
| Reuse | 384 | 24 | 141 | 16 | 90 | 21 | 39 | 4 |

Discarded units count superseded effort only. Late objections are a subset of applied cases. Across 270 paired comparisons, reuse reduced discarded work in 136, reduced total effort in 48, and avoided an expiry in three. None of the paired runs changed the number of objections arriving after the effect. These synthetic units do not measure human cognition.

### Three hosts, three worker failures

A and B endorsed the checkpoint of 29 results and C staged it. In a local rehearsal and again across three hosts, the harness interrupted workers before committing zero-based positions 32 and 59 and just after committing 43. The remaining worker finished. Each run produced 31 distinct continuation commits and 60 total results, with counts (10, 10, 40). Every result matched a separate uninterrupted replay of that input. The cross-site result digest was 05a8c4a7a48058695c7daa152f68a8bd014b0a5db68841171a0973078c59c499. Random inputs change the digest between runs.

### Reproduction

From experiments with Python 3.11 or newer, OpenSSL 3 and assertions enabled, run python3 -m unittest -q and python3 cognitive17.py. For the three-host experiment prepare disposable private directories with site_setup.py as in 0.15. Start python3 site17.py A and python3 site17.py B in the respective directories. On C run the following within the 125-second startup window.

```sh
TRIAL_FAULTS=before32,after43,before59 python3 site17.py C
```

Check the worker exit codes (0, 71, 71, 72) in sorted order. The harness preselects fault points only. Without TRIAL_FAULTS no faults are injected. Discard the test directories and private keys.

All 98 tests passed. The concurrent revision and effect test also passed ten additional runs.

## 0.18 · Cold recovery, standby witnesses and review scheduling

### Losing all workers and the working copy

Three hosts across two sites used independent local storage. The two producer processes exited after placing matching signed packages on A and B. C first loaded the package from A. A's endpoint then closed. Four C workers exited at injected failures before committing zero-based jobs 31 and 40 and just after committing 36 and 44. The host observed exit codes 71, 71, 72 and 72. It removed the disposable work directory, checked that it was gone and started a fresh process in an empty directory. That process obtained the matching package from B.

The package digest in this run was 4b0063a27c4def3cb0d35db407dbf25cda82c9ad20b0246933bccff9d49c4d95. The new population restored 29 results and committed 31 jobs. Its 60 results matched uninterrupted replay, with counts (10, 10, 40) and digest 5369c7fbe73c348aa1e8c8a551d7065b2eed2f0bebacb1337bc43427eb3cdd7a. The loss of C's work directory discarded 16 additional local commits. Their computations were repeated. Input bytes and digests change between runs.

This was process extinction with a surviving archive and a host bootstrap. The physical hosts remained online. The [recovery rules](recovery-contract.md) state the limits on authority and replay.

### Replacement under explicit prior authority

The [tests](../experiments/test_mad18.py) replace a silent witness, reopen the database and require fresh evidence. Negative cases include a short observation interval, stale proof, one observer, copied signatures, false acceptance, an unauthorized replacement and an existing objection. A late objection from the replaced party also blocks an approval pending application. A blocked case needs independent resolution.

### Timing and allocation

The [270 paired settings](../experiments/adaptive18.csv) reuse the 0.17 population model with reading credit. All FIFO trace hashes matched the archived reference. A second [1,440-row comparison](../experiments/window18.csv) crosses both policies with two minimum action ages and adds a ten-tick delay outside the eight-tick window. Every setting was replayed. Counts below pool the 270 settings with delays of one, four or eight ticks. Larger populations contribute more incidents. Neither reviews nor cognitive costs were measured on people.

| Policy | Minimum age | Units | Applied | Held | Expired | Objections after action |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| FIFO | 0 | 17,588 | 4,587 | 890 | 24,493 | 320 |
| Adaptive | 0 | 16,117 | 3,115 | 2,353 | 24,502 | 355 |
| FIFO | 8 | 18,488 | 4,055 | 1,020 | 24,895 | 0 |
| Adaptive | 8 | 17,106 | 2,509 | 2,583 | 24,878 | 0 |

Objections after action are a subset of applied cases. With no minimum age, adaptive allocation reduced expiry in 70 settings and increased it in 74. It increased late objections in 33 and decreased them in none. At delay ten, the 90 settings per policy produced 316 late objections for FIFO and 324 for adaptive allocation under either window. A delay bound cannot be inferred from this workload. FIFO remains the default.

### Reproduction

Run python3 -m unittest -q and python3 adaptive18.py in experiments with assertions enabled, Python 3.11 or later and OpenSSL 3. All 108 tests passed. The simulator regenerates both CSV files.

Use the 0.15 three-host setup with three fresh private directories. C must be able to reach A and B, and A and B must reach each other. Start python3 site18.py A, python3 site18.py B and python3 site18.py C on the corresponding machines within the startup window of 140 seconds. Check matching package digests, four injected exits, and four successful replacement exits. Use disposable copies only. Discard each test directory and private key afterward.
