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
