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
