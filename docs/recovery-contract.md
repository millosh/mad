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

## 0.11 · Recovery when the coordinator disappears

[Epoch journal](../experiments/epochs.py) · [Network trial](../experiments/epoch_trial.py) · [Failure matrix](../experiments/handoff_matrix.py)

An epoch is a numbered membership map and an application snapshot. The map assigns voter identities to hosts. A valid quorum covers strictly more than half the identities and strictly more than half the distinct hosts in the current map. Duplicate votes count once. This choice prevents two processes on one surviving host from authorizing work by themselves in a two-host deployment. It also makes that deployment unavailable if either host disappears.

Each active epoch has one decision slot for its successor and a separate slot for electing a recovery coordinator. Proposers use distinct ballot numbers. A checkpoint contains the queue, service positions, rate balances, admission receipts and synthetic result table. The entire successor, including its membership, is the value under decision. Work between checkpoint boundaries is speculative until acknowledged.

### Handoff rules

1. **Choose under the old membership.** Persist promises and accepted values. A later ballot carries forward the highest accepted value in its responding quorum. A recovery ballot with no recoverable value stops. The experiment does not invent a replacement checkpoint on a timeout.
2. **Stage under the new membership.** Record the same chosen value durably. A surviving member checks its predecessor. A new member receives the base and old acknowledgement list from the trusted proposer. Check the epoch number, continuity of retained identities and quorum. Reject a second value for the same position. A staged copy cannot vote in its new epoch.
3. **Activate.** Collect a new quorum of matching stages before allowing activation. Wait for a new quorum to confirm activation before reporting completion. Repeating the same installation is safe.
4. **Recover.** The survivors choose a coordinator in a distinct election slot. The winner queries the old voters at a higher ballot, recovers the decision and repeats installation, including on sites with a prior partial copy. No recovery request needs the vanished site's disk or a process there.
5. **Readmit or retire.** A survivor can start an additional voter with a separate journal. A new voter cannot vote before enrollment. A retired voter retains historical decisions but cannot vote in a later configuration that excludes it.

### Partitions

Loss of communication does not grant a new identity or membership. An isolated voter may retain an acceptance that never reached a quorum. On healing, recover the decision through a fresh ballot and copy the selected snapshot. Never merge two queues by appending both histories. In this trial the older minority proposal is superseded by a higher-ballot decision. The losing operation is synthetic and has no external effect.

### Interrupted serial operations

The [receiver](../experiments/interrupted.py) accepts a single length-delimited command at a time. An eight-byte operation ID and a four-byte length precede at most 4,096 payload bytes. Use a fresh ID per logical operation. On a connection-generation change, discard partial framing. A complete frame updates an application counter and stores the exact payload under its ID in one SQLite transaction. Repeating the ID with an identical payload returns the prior disposition without incrementing the counter. Reusing the ID for different bytes raises a conflict.

This is a cooperating host-side receiver on the return path from the guest. The driver itself has no durable receipt database. The sender can repeat a complete frame with its original ID only where the effect and its receipt are atomic. For uninstrumented serial effects retain an unknown result and hold dependent work for reconciliation.

### Boundaries

The experiment assumes trusted peers, isolated links, one coordinator failure after a chosen decision, stable voting identities, an available old quorum and access to an executable on the surviving host. The launcher on the failed site has no recovery role. Surviving peers use their own OS process facilities. They do not manufacture a new physical failure domain. A fresh peer trusts supplied witness lists. There is no independent certificate check, arbitrary join service, general log compaction, recovery from a second failed election winner or protection from hostile sites. The live test blocks protocol traffic at the application layer while leaving the test control channel available.

## 0.12 · Verifiable handoff after loss of the old quorum

[Certificate implementation](../experiments/certified.py) · [Network fixture](../experiments/live12.py) · [Admission tests](../experiments/test_certified.py)

This profile addresses one transition from a pinned starting membership to a fresh set of voter keys. It changes the 0.11 requirement to consult the old majority during recovery. The old majority must have decided before the loss, and the complete signed decision and checkpoint must remain obtainable.

### Identity, discovery and enrollment

Each participant starts with a run identifier, starting epoch, three pinned site public keys, its own endpoint and one referral. For the experiment the referrals form a ring. Each site issues a time-limited invitation to one fresh local successor key. An introduction binds the site, its address, referral, invitation, starting record and a challenge to the site's signature. A candidate demonstrates possession of its own key by signing the invitation digest and a fresh challenge. A peer follows referrals until it obtains a complete distinct set. It rejects an unexpected site, expired invitation, reused key, incorrect proof or incomplete ring.

The site names persist across the transition. Voting identities change at every site. This is automatic enrollment of invited keys at known sites. The fixture does not discover arbitrary unknown machines or grant them rights. Its network and issuers are trusted. The introduction endpoints must remain on a private lab network.

### Two separate decisions

1. The proposer binds the exact membership, epoch, starting record digest and serialized application checkpoint into a single plan. An old participant checks the roster it discovered and the invitation validity at signing time. Its SQLite journal commits that plan before the signature leaves. It can repeat the same seal but refuses a competing plan. This restriction can cause a hold if proposals split before a majority signs.
2. A successor verifies the pinned starting record, invited keys and a distinct old majority of seals. It stores the plan before signing its installation receipt. A successor can activate only its own stored copy and only after checking a matching new majority of receipts. A seal cannot substitute for a receipt. Installation does not require the old voters to be online.
3. The signed checkpoint carries the queue, balances, service positions, receipts and application results together. Each survivor checks the saved result trace and runs the same deterministic calculation. Comparing outputs detects disagreement. These are two replicas of one logical computation. This fixture grants no authority to repeat an irreversible external effect.

The implementation uses OpenSSL 3 Ed25519 signatures with separate purpose labels and SHA-256 digests of canonical JSON within this Python profile. Admission time is checked by the original signers. An accepted decision remains verifiable after invitation expiry. A repeated invitation challenge must still be fresh. The starting record must be independently pinned. There is no general chain synchronization or revocation service.

Strict old majorities intersect. With persistent sign-once journals and cooperative participants, two competing plans for the same starting record cannot both collect seals. This reasoning fails if a signer can roll back its journal or sign outside the protocol. The lab roles share an OS account on each site. This is a crash-fault experiment. It does not protect private keys against another process on the same account or establish Byzantine fault tolerance.

### Resource policy

Workers are separate from voting identities. A process consumes one simulated CPU unit and two memory units. For CPU budget c, memory budget m and local limit L, the hard ceiling is min(L,c,floor(m/2)). Demand requests one worker per two waiting operations, rounded upward. Growth reacts to demand immediately. Ordinary contraction requires two consecutive low-demand samples. Hard capacity reductions apply immediately, even during that delay.

The live fixture uses actual worker subprocesses with controlled budget inputs. These units are policy limits. Kernel memory enforcement, telemetry-based admission and capacity sharing among unrelated services are outside this profile.

## 0.13 · Ancestry, discovery and resource rights

### What identifies a history

A verifier starts with an independently pinned record. For each generation it checks the old seals and new installation receipts against the same successor plan. It derives the next root from the run, epoch, fresh keys and plan digest. Different valid subsets of witnesses to one plan yield the same root. A substituted checkpoint changes the digest. The next decision must refer to that root.

The [local view](../experiments/ancestry.py) atomically extends a SQLite list of verified roots. The chain must include the entire stored prefix, and no voting key may recur. This rejects a valid but shorter history after a restart. A first-time verifier can establish ancestry from its anchor. It needs an independent freshness signal to detect a withheld newer generation. The current fixture rotates keys within three stable site labels, verifies full histories and assumes the local database cannot be rolled back.

### Finding providers without a referral ring

A buyer sends a fresh challenge to a multicast group. Each provider answers from its service socket with the challenge, membership root, service name, endpoint, price and expiry bound by its signature. The buyer checks the root and sender key, echoed challenge, source endpoint and expiry before ranking offers. A discovery response confers no new voting identity. This experiment starts with verified members and discovers service endpoints. Multicast stays on the loopback interface with a zero hop limit.

### Market and failure rules

Prices are integer credits per slot per tick. A buyer chooses an offer under its ceiling and reserves price times units times duration before sending a signed bid. A seller serializes admission against all its unexpired grants. The response binds the bid digest and lease end. A refusal releases the reservation. An unanswered bid leaves funds reserved, and the buyer can resubmit the identical bid to recover the recorded decision. Changing an existing operation is a conflict.

The seller checks the signed invocation against the lease and tick. It limits distinct job strings to the allocated slots per tick. Duplicate invocations may recompute a pure result. Arbitrary external effects would need their own receipts. The market assumes cooperating wallets, a shared logical tick and private test transport. It provides no real payment settlement, transferable currency, incentive compatibility or protection from a dishonest buyer who discards its wallet.

### Reproduction boundary

The native and browser adapters support one tiny declarative module. A definition specifies a bounded affine transformation on a byte. Each generation transforms state once, increments its generation and consumes one of four steps. The native launcher exits. A Firefox worker instantiates its own worker script for the next generation. The browser returns the resulting description to a host that permits one final native child. The harness rejects unexpected state and serves only the fixed scenario on a temporary loopback origin.

The portable object consists of a definition, state and remaining budget. The two interpreters and the bridge must already exist. This is bounded reproduction under host permissions. It does not install executable code into another machine or establish an autonomous operating system.

### Correlated loss

Model a failure domain as a set of dependencies lost together. Eliminate all affected voters before counting the remaining majority. The five-guest experiment keeps the original membership threshold of three even when only two voters respond. It does not shrink the membership to make an outage disappear. A correlated loss that removes the majority requires a distinct prior handoff or an independent authority before work can continue.

## 0.14 · Which alternatives count?

### Reachability and purchase

A buyer sends a fresh signed challenge to one configured relay. The relay checks the pinned buyer, root and source. It broadcasts only onto its three downstream test links. Sellers return signed offers by routed unicast. A accepts an offer only for this root and nonce, an eligible seller, a future expiry and an endpoint equal to the packet source. A later bid and result bind the exact offer and invocation. The reply address comes from the fixture, never from a caller-selected forwarding target. Repeated discovery can cause repeated replies. This finite lab uses a receive limit and has no general replay cache.

The buyer supplies the dependency sets. For each declared fault set, at least one selected seller must have no dependency in that set. The pair must fit the wallet before bidding. Choose minimum total cost with lexical ties. Unknown placements are ineligible. Refuse if no pair qualifies. A candidate pair becomes active only after two grants and two verified results. Each reservation has its own lifetime. A partial acquisition requires reconciliation and cannot be advertised as redundant. There is no atomic bundle commit.

### A successor may change its implementation

The parent proposes six single changes to its affine byte module. Keep the schema, authority and charge fixed. Check the output, generation, remaining fuel and acceptance marker at every legal input, including exhaustion. Only a cheaper equivalent candidate proceeds to a target probe. A failed check leaves the original selected. A later price change can switch back. The comparison covers the specified finite domain. It says nothing about time, memory side channels or general program equivalence.

The eight bytes in order are version, mode, multiplier, offset, state, generation, fuel and marker. Valid inputs have version 1, mode 0 or 1, marker 77, and generation plus fuel equal to four. Zero fuel produces a refusal marker of zero. The trusted harness controls lineage. A copied frame alone cannot enforce an aggregate budget against replay. The two adapters have fixed privileges and the search cannot install a new interpreter.

### Recovering a majority

During combined loss, retain the original threshold. The successor retries a failed prepare with a higher ballot, up to ballot nine in this fixture. On reconnection, recover the highest accepted value from a majority before extending the queue. If no majority returns during that window, the service stays paused. Permanent erasure of all evidence remains outside this protocol.

## 0.15 · Separate capabilities under failure

### Negotiating through independent relays

The buyer signs a fresh nonce, eligible paths and ordered profiles. Each profile is an exact tuple of schema, implementation mode, charge and right. The seller returns its signed profile list, the request digest, relay identity and first mutually supported choice. Both parties check the local allowlist and the finite behavior check from 0.14. Even a correctly signed second choice fails when a more preferred common profile appears in the same offer. A seller can still omit a capability. There is no remote attestation.

An invocation includes the original query, offer and input. The relay forwards only a known binding, and the seller verifies the proof again. The buyer checks the result signature, invocation digest and expected affine value. The two paths have distinct relay processes and links but common endpoints, trust inputs and physical hardware. Repeated pure invocations are harmless in this fixture. There is no general lease expiry or protection for external side effects in this experiment.

### A right to finish a batch

Before disruption, A and B journal and sign the same grant. It binds the trial root, checkpoint, designated C, effect and fixed interval [29,60). C verifies both signatures, persists the grant locally and only then acknowledges receipt. Acknowledging a staged copy does not elect a writer. On restart, C checks both signatures again. It may recompute the authorized pure outputs and compare them with its local journal. It may never extend the interval or turn that grant into permission to perform an external write.

Timeouts are observations of reachability. The grant and its limits remain identical whether the other processes stopped or a link failed. The ordinary three-voter log still needs two distinct voters. A and B are process identities in one originating site. Their two signatures do not imply two independent power domains. An unprepared loss of that site can still prevent recovery.

### Attention is a separate capacity

Distinguish a report, a queued prompt, a review consuming one unit of attention, and a decision releasing work. One decision can release a group. The simulation key contains the incident tick, group, action and authority epoch. It assumes one recipient and identical requested outcomes within a key. A real implementation needs to preserve conflicting accounts, affected parties and new evidence. Inbox merging assumes a common reachable decision interface, even when groups cannot coordinate directly. It grants no additional authority.

## 0.16 · When is there enough evidence?

### Reports and decisions

The [review inbox](../experiments/evidence16.py) scopes a decision to one trust root, incident, affected group, action and authority epoch. Two witnesses and an operator hold separate keys. Each witness signs an immutable final report containing its vote and a short explanation. Exact retries add nothing. Different signed accounts remain visible, including two different accounts from the same witness.

The operator signs a digest of the entire ordered view and a decision. Under a database write lock the inbox recomputes that view. Approval requires both expected witnesses, one report each, and two clear votes. A hold can be signed sooner. A stale view, conflicting decision, missing report, objection or inconsistent witness cannot authorize a restart. If new contradictory evidence arrives after approval, the old decision remains recorded and status changes to review required. A new scope is needed to decide again.

This component records decisions only. It cannot retract an effect already performed. The model assumes a provisioned witness set, immutable final reports and a trusted local database. A real actuator would need its own atomic check and fencing. Missing reports are meaningful when the party has a veto. For interchangeable discovery candidates a missing reply need not block another compatible response.

### Transfer interruption

B saves the complete endorsed package before acknowledging A. C commits the package and its receipt data together. A signed staging receipt binds C, the root and the package digest. B records confirmation only after verification. If C dies before commit, it holds replay until it receives the package again. If C dies after commit, its next process can confirm the same durable package without treating it as a new grant. A conflicting package cannot replace the journaled one.

The [fault harness](../experiments/site16.py) drives a fixed sequence of restarts and assumes that B's disk survives. The sender retains its outbox. Losing both that disk and the last source before C commits still loses the continuation. The experiment addresses pure repeatable computation. Neither a missing acknowledgement nor a retry establishes exactly-once external execution.

## 0.17 · A changing set of witnesses

A [review](../experiments/witness17.py) has a pinned key directory, a changeable set of two to sixteen witnesses, an operator and a separate roster authority. The directory fixes the possible participants. Each signed report names its author, scope, epoch, previous report digest, vote and reason. A revision supersedes only that author's current account. Exact repeats do nothing. A signed gap or fork in the current epoch blocks the review and remains in the journal. Resolving that condition requires a separate review.

A signed membership change must reference the exact current view. A departing witness must have cleared the action. Silence cannot be used to remove a required witness. Each accepted roster change advances the epoch, invalidates authorization, drops previous clearances and carries forward outstanding objections. The same witness must revise a carried objection. All members must clear the action in the new epoch. A permanent loss of a silent required witness can therefore block progress. This is a conservative authority rule. It does not elect a different consensus quorum.

The operator signs the view including the ordered membership and signed accounts. Applying that approval and receiving a revision compete for the same SQLite write lock. The first committed update determines what the second operation sees. A recorded effect finalizes the review. Later reports require a fresh incident. The only effect here is an idempotent local marker. An external actuator would have to enforce the same ordering at its own boundary. An objection in transit can still arrive too late.

### Survivor recovery

The [worker experiment](../experiments/site17.py) reuses the limited two-signature grant from 0.15 and the durable receipt from 0.16. The host starts a population of four workers once. Each verifies the staged grant and competes for a local transaction. The next job follows from durable progress. The transaction stores its queue snapshot, result and unique sequence record together. Before commit a crash leaves the old position available. After commit the next worker sees the new position. Neither worker identities nor exit codes choose a successor.

The destination and job interval are preauthorized. The population shares a trusted disk and one SQLite writer lock. This test serializes work and copies an entire small checkpoint for each job. It establishes no speedup. No process is spawned in response to a failure. Losing all workers requires external startup. Loss of the common disk, a permanently stuck writer, interrupted confirmation and external side effects require independent recovery rules.

## 0.18 · Recovery from absence

### Cold start after worker extinction

The [cold-start experiment](../experiments/site18.py) separates computation, storage and activation. A and B each persist the same package on their own disk before their respective producer exits. The package carries two signatures over one fixed authorization for C, the original checkpoint and a pure workload. The two archive endpoints respond to authenticated pulls. A serves the first copy and closes. B can serve the same grant later without a filesystem shared with A or C.

C's host harness starts an initial population, observes every worker exit, discards the work directory and starts a fresh boot process. That process has only installed code, identity, the trial trust root and archive addresses. It tries the configured endpoints with bounded retries. A timeout can trigger another attempt. A package with invalid endorsements cannot authorize work. Exhaustion of the search stops recovery. The checkpoint is the source of truth for a new local queue. No remote filesystem or previous C database is mounted.

A host activation mechanism and independently retained information are essential. The experiment deliberately supplies both. It does not recover from erasure of all copies. Recovery repeats any speculative work since the certified checkpoint. This is suitable for the pure fixture. External effects would need independent durable receipts or fencing. Once started, workers on C still serialize progress through their new local SQLite file.

### A missing witness

The [standby policy](../experiments/standby18.py) applies only to roles declared substitutable before review starts. Pin each old-to-new assignment, the key directory, three observer keys and an absence interval in the review root. A registrar signs the exact current view, old and new identities, observation interval and expiry. At least two distinct observers sign that same statement and the proposed substitute signs acceptance. All signatures have separate purposes. The supplied logical clock must be trusted.

An interval shorter than the configured delay, an expired statement, an unknown substitute or an outstanding objection by the missing witness prevents substitution. Non-substitutable roles stay required. A roster change, its proof, epoch increment and approval invalidation commit together. Other witnesses' objections survive. Every clearance must be renewed. A late signed objection from the retired witness in its retirement epoch blocks the review if received before the local effect. An old clearance cannot reinstate authority. A completed effect remains final.

These observer statements are synthetic. Distinct keys do not establish independent observation, physical separation or genuine absence. This policy explicitly delegates a role. No timeout on its own can waive a veto or lower a voting threshold.

### Spending attention

The [adaptive allocator](../experiments/adaptive18.py) sees current workload, remaining effort, known objections, expiry, capacity and the current tick. It receives no future event schedule. For each candidate compute the last useful review tick as expiry minus one for a hold or expiry minus three for an approval. The latter allows two ticks before action. Exclude cases whose remaining cost exceeds the current budget plus the later capacity through that last tick. Reconsider on every scheduling opportunity. Among feasible cases prefer known objections, then earlier deadlines, less remaining work and finally lower incident ID. This heuristic assumes nominal future capacity and cannot guarantee service to every group.

The optional action window sets the earliest effect tick relative to opening. If review finishes at r, an ordinary approval takes effect at the later of r+2 and opening+window. Updates at that tick are processed first. Capacity allocation cannot change who is authorized or override an objection.
