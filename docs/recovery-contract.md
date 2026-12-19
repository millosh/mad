# M0 · Recovery across failure domains

Draft contract for the 0.9 experiments. The unit of recovery is a **chosen checkpoint**. This fixture makes no promise about unacknowledged local changes after it. The only application effects are records of a reversible byte transformation inside the snapshot.

## Replicated state

The three fixed voters A, B and C have separate durable stores. They trust the other lab participants and the isolated links. A slot names one immutable checkpoint. A ballot identifies a single proposal attempt within that slot. A voter durably remembers its highest promise, accepted ballot and accepted value. Ballot assignments and successor order are fixed in the experiment.

1. Obtain promises from at least two distinct voters. A voter refuses a ballot below its durable promise.
2. Adopt the highest accepted value in the responses. A recovery without an accepted value stops. A new slot may start with a proposed value.
3. Ask voters to persist the selected value. Acknowledge only after two acceptances. One surviving copy can carry the bytes, but cannot alone authorize a new decision.
4. Restore scheduler configuration, queues, service positions, floors, meter balances, receipts and application results together. Validate receipts against the stored results before resuming work.
5. For this workload, use a fresh slot for the next checkpoint. A new slot is never used to overwrite an uncertain decision in the preceding one.

This is a fixed sequence of single-decision rounds. Each pair of majorities intersects. The voter in the intersection carries information about accepted values forward. A later promise also prevents an older ballot collecting votes there. This relies on durable votes, distinct identities, correct proposers and unique ballots. The fixture has no general leader election, arbitrary log catch-up, membership change, independent client read protocol or defense against dishonest voters. Reusing the same voter name with a blank disk violates the assumptions.

## Clock transitions

A token balance is stored in billionths of a unit. A different boot identifier invalidates the previous monotonic timestamp. On the first fresh poll, preserve the stored balance and rebase the tick to the current sample within the scheduling transaction. An old receipt remains readable without advancing the clock. A backward clock on the same boot still causes a hold. Time during an unknown gap earns no refill.

The optional checkpoint operation records partial refill even when no work fits. Invoke it periodically or before an orderly shutdown to bound the amount of earned time that a restart can discard. A crash before that transaction commits may lose the latest partial interval. Neither replica count nor restart count creates budget. In the guest trial, a logical tick of zero isolates the debit from throughput and host timing. Real Linux boot IDs distinguish the epochs.

## Driver replacement

The serial driver's lifetime is shorter than the guest's. A nested Genode init receives two successive configurations from dynamic_rom. The first driver instance disappears and a differently named instance of the same binary starts. The USB host controller, terminal crosslink and echo application live outside that nested init. The host keeps the original USB backend socket open.

An attachment message is evidence that enumeration progressed. Mark the new path usable only after a fresh challenge returns intact. An unanswered write has an unknown outcome. The experiment deliberately leaves an idle interval during replacement. It gives no exactly-once guarantee for in-flight serial output.

## Failure decisions

| Observation | Permitted response |
| --- | --- |
| A stops answering | Begin a new ballot with the available peers. |
| Only one voter replies | Hold the decision. |
| A higher ballot has been promised | Refuse the stale attempt. |
| Two survivors report different accepted ballots | Carry the value from the higher ballot into the acceptance round. |
| A fresh boot sees an empty bucket | Preserve zero and wait for measured refill. |
| The replacement attaches but an echo times out | Report readiness unconfirmed and stop the trial. |

See the [experiment log](results.md) for the workloads and [voter tests](../experiments/test_replica.py) for the negative cases.

## 0.10 · Changing one voter

The [three-host fixture](../experiments/mesh_trial.py) extends the preceding contract with a single membership change per run. A site is a trusted launcher and transport endpoint. A voter is a separate process with its own identity and SQLite file. A site can outlive multiple voters. Identity labels in the voting helper stand for positions in a particular membership. The value agreed at handoff identifies the replacement occupying the vacated position.

1. **Replicate.** Choose the scheduler and result snapshot in the first slot. This experiment checks all three copies before injecting the fault. Work is paused at that boundary.
2. **Detect.** The launcher observes that its voter subprocess has exited. The workload selects which process to stop. Both surviving peers poll that site. Reachability of the launcher is an explicit requirement here.
3. **Compete.** Each survivor proposes itself and a fresh replacement identity for the failed position. Both use the old membership's terminal slot, randomized retry delays and separate ballot sequences. The highest accepted proposal must be carried forward. The two survivors must agree before either can install a replacement.
4. **Close the old membership.** An old voter that accepted a terminal proposal refuses subsequent first-slot requests. Old voters have no further work slot. The winner checks the matching snapshot and handoff at both survivors. If the old majority cannot be obtained, recovery stops.
5. **Install.** Each site starts a voter for the new membership in a separate process. The failed site receives a fresh identity with a new file. An installation loads the agreed snapshot, reads it back and only then exposes voting under the matching plan. An identical repeated installation returns the same identity. The fixture requires successful installation on every site before resuming the workload.
6. **Resume.** Restore and verify the saved results against the receipts. Complete the remaining synthetic work. The winner and the replacement must choose the new result together before the third site learns it. Compare the complete serialized results on all three.

The two election candidates can converge on the same plan even when each initially nominates itself. A successful proposer may therefore learn that its peer should lead. Leadership ends with this recovery. The earlier fixed successor in the VM experiment remains as a separate control.

The handoff assumes cooperative sites, an intact launcher on each machine, known membership, a complete checkpoint and one isolated failure. The recovered site trusts the installing coordinator. There is no independent certificate verifier on an empty site. A coordinator crash during installation, simultaneous replacement of several voters, and a durable restart of the site management process are outside this fixture. A failed attempt can stall. Operators must not infer permission to initialize an independent replacement quorum after a timeout.

## 0.10 · Driver failure

A separate Genode experiment uses a single static driver configuration. No planned successor or scheduled configuration switch exists. A nested init component checks heartbeats every 500 ms with restart_after_skipped set to 3. The lab driver deliberately traps in its execution thread. The expected evidence is a fault marker, the guest exception attributable to the driver, another USB attachment and successful fresh binary challenges on the original host connection. Any missing evidence fails the test.

The byte that triggers the exception has an uncertain delivery outcome and is never replayed as application work. Driver continuity, device continuity and application-level certainty are separate properties. A real deployment would also need a restart budget, protection against repeated failures on the same input and escalation when the device cannot be recovered.
