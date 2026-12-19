# What is MAD?

MAD began with a question about mass administration. When we ask a dispatcher to do work on our behalf, which parts of that work actually require the dispatcher to stay alive?

Imagine a web server handling a request for a summary. A language model accepts the text and asks a graphics provider for memory and computation. The web server can answer thousands of unrelated requests while the model works. The graphics provider can divide capacity among several models. If the program that introduced the three services exits, why should any of them stop?

MAD is a design for building systems out of **peers that can provide services, consume services and arrange for their successors**. It asks how far that idea can extend, from an application installed under an existing operating system down to the software that starts a machine. Its most demanding test is whether the participants left after a failure can reconstruct a useful service within their remaining permissions and resources.

This is a research project. The [experiment log](results.md) distinguishes measurements from plans. The [design draft](concept.org) contains the initial contracts, executable examples and milestone criteria. The following account explains why those pieces belong together.

## Contents

- [From dispatcher to peers](#from-dispatcher-to-peers)
- [Inside a module](#inside-a-module)
- [What can disappear](#what-can-disappear)
- [One request through the mesh](#one-request-through-the-mesh)
- [Reproduction and repair](#reproduction-and-repair)
- [What survives a crash](#what-survives-a-crash)
- [Continuity and cold reconstruction](#continuity-and-cold-reconstruction)
- [Who pays for a clone](#who-pays-for-a-clone)
- [Human attention](#human-attention)
- [Devices and virtualization](#devices-and-virtualization)
- [How to evaluate MAD](#how-to-evaluate-mad)

## From dispatcher to peers

An ordinary dispatcher is a useful place to start. It knows how to receive a request, identify its origin, find a handler, start it and report the outcome. It can provide a stable interface while implementations change. As the number of handlers grows, however, a simple request from one handler to another can depend on the continued availability of that single program.

The first design change is to let a handler address another provider directly. The second is to let it locate a replacement. The third is to let it establish a new provider when none is available and the caller has the means to do so. At each step there is less that must pass through the original dispatcher. We can test each change while leaving a working dispatcher in service.

The resulting **mesh** is the collection of relationships that exist at a particular moment. There need be no complete membership list. Two peers might learn about each other through an inherited connection, a local directory or an introduction from a third peer. A directory is useful wherever it saves repeated discovery. In the [multicast experiment](results.md), already authorized providers answer a local request with a signed offer. The consumer can compare prices without knowing the service addresses beforehand. Its failure should affect only the operations that actually depend on it.

Equality here concerns the roles a module can play. A browser extension can offer a service to a server and ask that server for another one. The extension remains subject to the browser's permissions. A device owner can refuse a request from the process that launched it. A machine administrator can still shut the machine down. A graph of peer relationships can contain a strict hierarchy of resource grants.

A collection of peers can itself present a single service. A consumer might see one inference endpoint backed by a router, several model workers and two device owners. If the collection preserves the promised interface, the consumer does not need to learn its internal arrangement. To evaluate reliability we must still know which dependencies those workers share.

## Inside a module

A useful way to specify a module is to answer five questions. Consider a model that serves short summaries.

| Responsibility | Question | Example |
| --- | --- | --- |
| Plankkernel | How does this instance begin? | Obtain the approved model, bind a channel and establish readiness. |
| Communication | How does a request reach it? | Accept a stream, signal cancellation and return chunks of text. |
| Translation | What does the request mean here? | Check input limits and turn text into tokens. |
| Core | What work does it perform? | Evaluate the model and generate tokens. |
| Behavior | When should it act? | Queue a request, choose a smaller model if permitted, ask for capacity or decline. |

These are five responsibilities. A small program can implement all five in one executable. A large program can delegate translation or behavior to other peers. Some modules can use the incoming representation unchanged. A service that delegates every decision still needs a local way to stop waiting when the decision service fails.

Separating behavior from the core lets us ask a precise experimental question. If we keep the model and workload fixed but change when a second worker starts, what happens to completion time, energy use and rejected work? The model code alone cannot tell us whether another instance is useful. The answer depends on demand, available memory, startup time and the consumers competing for the same device.

A module **definition** describes a version, its requirements and the service it offers. A **logical identity** names the service people expect to find again. An **instance** is one running realization of that definition. Its endpoint, grants, budget and current state can change. A **receipt** records what is known about a particular operation. Keeping these concepts separate lets us replace a worker without assuming every old request should run again.

## What can disappear

The plankkernel is the smallest startup procedure that a module needs in a particular environment. Each module specifies its own. Many modules may share an implementation. A successor must have access to the procedure even after the previous invocation has ended.

On Linux this could be a short sequence that opens resources, starts a process, checks readiness and releases its own copies of the handles. On Windows a different adapter might arrange the equivalent transfer. On Android the host may stop the application. In Firefox a module may have only extension APIs, messaging and storage. A module should advertise what that environment actually permits. A managed runtime, including a JVM, can be a service for modules that need one.

On bare hardware the first plankkernel could also be the bootloader. Firmware could enter it directly, or a loader such as GRUB could load it. It must leave behind working means to execute code, allocate memory, handle interrupts and isolate mutually distrustful participants. Whoever retains those powers remains part of the running system. A bootloader that exits while one indispensable manager owns everything has solved only the first startup problem.

The practical test for disappearance is to list each duty and its next owner. Who holds the listening socket? Who accounts for memory? Who can revoke access? Where is the next copy of the startup code? Stop the launcher and exercise every promised operation, including starting the following generation. This last step catches a common hidden dependency on the original launcher.

## One request through the mesh

Return to the web server. The following is a proposed interaction, useful as a contract test for future implementations.

1. The web module accepts a request with a deadline and a limit on what data may leave the host. It assigns an operation identifier and asks for a summarizer with compatible input and output formats.
2. Two providers respond. One has free capacity elsewhere. The other is local and busy. The data restriction removes the remote option before price or speed enters the decision.
3. The local model estimates its queue time and asks a graphics owner for a bounded allocation. The owner checks the model's grant, available memory and the budget of its parent group.
4. If admission succeeds, the model streams an answer. The web module can cancel when its client disconnects. The device owner may need to finish a noninterruptible operation before releasing memory.
5. If the deadline cannot be met, the model can return a refusal with a reason. An alternative such as a smaller model is valid only when the caller agreed to that change.
6. The web module records the outcome it observed. The graphics owner accounts for the work it performed even if the client departed before seeing a result.

The peers exchange requests horizontally. Responsibility for the effects remains local to the place where each effect occurs. Knowing the address of the GPU owner does not give the web server permission to allocate GPU memory. A request identifier helps correlate events across peers but carries no authority by itself.

## Reproduction and repair

A busy network service can create more workers. This is useful when workers spend time waiting on independent operations. It can be harmful when they all contend for a saturated link. A sensible behavior policy observes the queue, estimates how much work a new instance could complete after startup and reserves resources before launching. It waits for sustained low demand before retiring a worker. Otherwise a short burst can cause repeated creation and destruction.

There are three different abilities to test.

- **Replication** adds a provider while the original still runs. The original may supply everything required for startup.
- **Replacement** transfers a role. A new instance must establish which resources and pending operations it can take over. The old one must lose the ability to perform conflicting work.
- **Reconstruction** starts from what other participants retained after a loss. The missing instance cannot be consulted. Its executable, compatible state, authority and startup dependencies must be available elsewhere.

The distinction matters when drawing on biological ideas. [Wang and Suda's Bio-Networking Architecture](https://escholarship.org/uc/item/3333g25h) and [Suzuki and Suda's middleware work](https://www.cs.umb.edu/~jxs/pub/jsac05.pdf) suggest studying populations of services through local interactions, resource use and changing demand. In MAD this suggests experiments with a burst of demand followed by scarcity. Measure which services remain accessible when individually sensible decisions compete for a shared resource. An infrequently used recovery service can be essential to the survival of the whole population.

[Wiedermann's autopoietic automata](https://doi.org/10.1016/j.tcs.2007.04.010) and [Fürer's analysis](https://arxiv.org/abs/0911.2324) motivate a different question. What description can a running system pass on that enables the next generation to reproduce? A worker that invokes a permanently available factory relies on that factory at every generation. Take the factory away and the difference becomes observable. MAD uses this question to investigate dependency chains. A successful process launch alone says little about the stronger mathematical or biological senses of self-production.

## What survives a crash

In the [peer experiment](../experiments/peer_trial.py), three owners run as separate processes. B and C have the information and limited authority needed to replace A. Both can notice that A no longer answers. Neither can safely conclude from silence alone that A has lost control of its resource.

We suspended A for 700 milliseconds. It kept its lock. Neither peer replaced it. We then terminated A. The operating system released the lock, B acquired it and a replacement answered a discovery request 354 milliseconds after the loss in that run. C did not start another owner. The new process retained the logical identity and existing receipts. It also retained the budget constraint that had prevented early admission. A second loss found no remaining recovery credit.

The limit of one attempt makes a difficult tradeoff visible. The winner spends the credit before starting the successor. If it dies between those steps, the service can remain down. Simply refunding the credit after a timeout could permit a second launch while the first is still in progress. The test chooses to stop for reconciliation in that gap. A later experiment should interrupt the winner at each step and record what another peer can establish.

The lock works here because all processes share a trusted host and filesystem. Two machines isolated by a network failure might each see a locally available resource. To admit exclusive writes across that boundary, the resource itself needs a way to reject an obsolete owner, or the system needs another enforceable guarantee of exclusivity. Without one, affected writes must wait.

The [two-host experiment](../experiments/peer_pair.py) gives one surviving resource owner the final say over results. A replacement can finish the work while an earlier worker is still running. Its late result is rejected by generation. That version cannot restore a lost store. The [three-guest experiment](recovery-contract.md) copies the queue, budgets, receipts and results to a majority before acknowledging a checkpoint. After the original guest and disk disappear, the two survivors recover that checkpoint. One surviving voter alone must wait.

In the [three-host membership trial](results.md), the two survivors both propose themselves as recovery leader. They agree on a leader and a new identity for the missing voter before the replacement can vote. When the same site failed in two different runs, different peers led recovery. This experiment keeps a launcher alive on the affected host. In the [next trial](recovery-contract.md) the coordinator disappears during installation. The survivors recover the chosen plan without the failed host, run a new voter on one of their own machines and later retire it. A second process on the same machine adds no independent host capacity.

Can the original majority disappear too? In the [signed handoff](recovery-contract.md) it signs a single successor plan while it is still available. A surviving copy carries the decision and the checkpoint to newly invited peers. They independently verify it and wait for their own majority to confirm installation. The old majority can be offline by then. The new group cannot reconstruct a missing decision simply by agreeing that it needs one. The [ancestry verifier](../experiments/ancestry.py) checks a succession of these decisions and remembers the newest history it has seen. A new peer still needs a way to learn whether a later generation exists.

Even perfect ownership transfer leaves a second problem. In the [device experiment](../experiments/process_matrix.csv) the owner records its intent, performs a write and records a receipt. Kill it immediately before the write and the receiver gets zero bytes. Kill it immediately after a 256-byte write but before the receipt and the receiver gets 256. The successor sees the same unresolved intent in both cases.

Repeating the request risks duplication. Omitting it risks loss. A receiver that remembers operation identifiers, a reliable query about the effect or a transaction spanning both records can change the decision. Where none exists, reporting an unknown outcome is useful information. The new owner can become available for independent work while holding operations that depend on the disputed state.

## Continuity and cold reconstruction

Suppose hosts A, B and C each run a worker. After losing any one host two workers remain. Now stop every process on the surviving hosts. The worker needs a catalogue, the catalogue needs networking and the network normally obtains its settings from the catalogue. A local seed can bring up networking independently.

| Hosts holding an independent seed | Single-host losses with a live worker | Single-host losses allowing a cold start |
| --- | --- | --- |
| None | 3 of 3 | 0 of 3 |
| A | 3 of 3 | 2 of 3 |
| A and B | 3 of 3 | 3 of 3 |

The [executable model](concept.org) starts with surviving inputs. Whenever all prerequisites of one startup rule are available, it adds that rule's output. It repeats until nothing changes. The accumulated set is the closure of those inputs. A cycle can start if one accessible alternative enters it. Adding more consumers around a closed cycle cannot create that first input.

A reachable target still needs a feasible schedule. Two steps may both assume exclusive use of the same device. A credential might expire before a slow restore finishes. Two apparently independent copies may share the only power supply or depend on the same person. Each assumption belongs in the failure model. The table counts deliberately chosen cases and assigns no probability to them.

## Who pays for a clone

If every new process receives a fresh allowance, a busy service can multiply its share simply by creating children. MAD therefore treats resource grants as linked. In the network prototype a request must fit the leaf, its group and the parent budget. The accounting operation debits the path together. A failed check leaves the other balances available.

For a renewable byte budget, elapsed time earns credit at an agreed rate up to a burst limit. A separate operation budget bounds the number of tiny requests. The prototype counts payload bytes. A wire-level guarantee would also have to account for traffic such as retransmissions and headers. Memory needs a different rule because an allocation remains occupied until released. Device access can require exclusive ownership. Folding all these costs into one number would conceal which limit actually prevented admission.

A ceiling tells us how much work may run. It does not decide who goes next. The [scheduler](../experiments/fair.py) compares bytes already served divided by weight among competing groups, then among clients inside the chosen group. A group with twice the weight receives approximately twice as many bytes under sustained eligible demand. If the shared budget needs time to refill for a large packet, waiting can avoid letting a stream of small packets consume every refill.

In the live test, A had one share and B had two. A split its share equally between x and y. B served only z. Out of 60 equal-sized UDP datagrams, x and y each sent 10 and z sent 40. With unequal packets, compare bytes. Our first implementation mishandled the instant between removing a packet and replenishing its queue. It advanced the returning client too far. Measuring the active set before removal corrected that error in the [twelve simulated cases](../experiments/fair_matrix.csv).

The original scheduler persisted only meters. The [durable version](../experiments/durable.py) also restores queued work and relative service positions. When we restarted after every admission, the original policy allowed one client to win all 120 decisions. The durable version reproduced the uninterrupted sequence. Across a reboot the scheduler preserves stored balances and gives no credit for the unmeasured gap. A separate checkpoint can preserve earned partial refill, even when the next packet is too large to send. The [scaling trial](results.md) also tracks the cost of creating workers. On one burst trace, reducing occupied worker time by about two thirds doubled the number of starts. A real GPU introduces a further complication because one long-running operation can delay a short one even when their eventual shares are correct.

## Human attention

A service can be cheap in machine time and expensive in human effort. Suppose ten peers discover the same missing approval. Ten independent prompts require a person to reconstruct the same situation repeatedly. A single decision can cover those reports only if the incident, person and scope coincide. A change of scope may require a new decision even when the error message looks identical.

The [attention model](../experiments/attention.py) stores a key for that combination. It distinguishes a covered request, an expired request and one that must wait because a person is unavailable. It can count interruptions under a simulated policy. It cannot measure fatigue or infer that someone consented. Saving an interruption never enlarges a grant.

A useful evaluation would report the number of distinct decisions, time spent waiting, unresolved incidents and incorrectly merged requests. A policy that suppresses all alerts scores perfectly on interruptions alone. That is why completion and missed decisions must be reported alongside them. The same reasoning applies to a recovery plan that quietly assumes a specific administrator is always awake.

## Devices and virtualization

A device owner can expose several virtual devices, each with its own identity, quota and lifecycle. One client may pause its port while another continues. If a physical device is shared, the owner must preserve the properties it promises each consumer. For a serial device, writes can interfere even when every byte stays within quota. Isolation may require separate channels, framing or exclusive sessions.

In this sense MAD can perform a hypervisor's work at a service boundary. It assigns resources, mediates access and presents a virtual view to a client. A full machine hypervisor must also handle execution, memory protection, interrupts and device access at a lower level. No current MAD experiment establishes that full set of guarantees.

The [driver study](driver-reuse.org) explores several ways to reuse existing work. A module can call the host's driver interface, bring an operating system subsystem into a process, adapt selected driver sources to a compatibility environment or connect to a guest that runs its native driver. The right choice depends on the driver, its dependencies, licensing, isolation and the failure behavior the consumer needs. Windows support remains a research target.

Two experiments exercise different boundaries.

- **NetBSD rump** supplies real networking code inside separate workers. On a private shared-memory link the [socket experiment](../experiments/socket_trial.py) moved 4,096 binary bytes over TCP, closed one direction and received a reply. It also exchanged connected UDP traffic. The application checks endpoints and invalidates handles. Existing connections do not migrate to a replacement worker.
- **Bounded evolution** changed the implementation of a byte transformation after checking every allowed input and the target adapter. The [Linux and Genode experiment](results.md) passed a four-step description between fresh Linux processes and an existing Genode component. A host still carried each message.
- **Genode on NOVA** ran a Linux USB serial driver in a guest under QEMU. Two boots attached an emulated FTDI device and delivered guest log output over the USB path. The separate UART capture matters because ordinary boot messages alone would leave the driver path untested. A [later guest](results.md) returned arbitrary binary payloads through the same USB device on three boots. A nested supervisor then replaced the serial driver inside the running guest. A fresh echo confirmed that the new instance could use the original USB connection. A subsequent fault-injection experiment verified two consecutive crash recoveries in each of three boots using Genode heartbeat supervision. An interrupted frame can also be retried safely when a cooperating receiver records its effect and receipt in one transaction. Physical hardware remains untested.

These tests can evolve toward the same consumer contract. An application should be able to ask what operations a port supports, what happens on disconnect and which effects can be reconciled. It should learn about a weaker guarantee before it submits an operation that requires a stronger one.

## How to evaluate MAD

The project advances by making claims that can fail. The milestones organize those claims. Experiments from a later milestone can reveal a defect in an earlier contract before either milestone is complete.

| Stage | Decisive question |
| --- | --- |
| M0 · Contract | Do different implementations agree on identity, authority, refusal, uncertain outcomes and replacement? |
| M1 · Simulation | Under which workloads and failures do populations recover, starve or demand intervention? |
| M2 · Startup | Can a Linux launcher exit and leave a successor capable of repeating the handoff? |
| M3 · Recovery | Can surviving peers restore a useful service while preserving budgets and excluding obsolete owners? |
| M4 · Portability | Can independent environments satisfy the same observable contract and start from declared inputs? |
| M5 · Pilot | Can a limited service run alongside the existing dispatcher with a tested return path? |

To contribute, pick one claim in the [experiment log](results.md). Reproduce the baseline, change one assumption and report the workload, failure point, observations and any result that contradicts the claim. A small example that breaks a guarantee is particularly valuable. For example, add a second failure between the recovery debit and the next launch, or make two independent seeds depend on one unavailable input.

The long-term question is how much of a working system its surviving participants can rebuild. A useful answer names the service restored, the inputs that survived, the resources spent, the effects still in doubt and the human decisions required. That gives us something to compare across a browser, a host operating system and a machine starting from firmware.
