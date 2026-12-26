# MAD

Can a program start a successor, hand over useful work and disappear? Can a surviving peer restore that service after both the program and its launcher are gone?

MAD is an experimental design for a mesh of services that can run on different operating systems. A module may wrap an existing driver, compose other modules, or implement its own service. A consumer asks for a capability. The provider decides what it can do within its authority and resources.

[**What is MAD?**](docs/what-is-mad.md) covers the architecture, a worked recovery example and the limits of the experiments.

[Draft design and implementation plan](docs/concept.org) · [Experiment notes](docs/results.md) · [Recovery contract](docs/recovery-contract.md) · [Driver reuse study](docs/driver-reuse.org)

## A module in five parts

| Part | Responsibility |
| --- | --- |
| Plankkernel | Start an instance, transfer responsibility and exit |
| Communication | Exchange messages with peers |
| Translation | Validate requests and map representations |
| Core | Perform the service |
| Behavior | Decide when to act, delegate, scale or retire |

A single implementation can combine these responsibilities. The bootstrap step can end because persistent duties have identifiable owners. For example, a virtual serial port still needs an owner to enforce its quota and forward bytes.

## Questions we test

* Does a replacement inherit the service identity without inheriting obsolete authority?
* Can a peer distinguish a lost reply from a lost operation?
* Does a popular service starve its neighbors?
* Can ten reports of a single incident result in one human decision?
* Can the complete service start again after every running process stops?

## Status

The [0.18 experiments](docs/results.md#018--cold-recovery-standby-witnesses-and-review-scheduling) test complete worker loss, standby witnesses and scheduling under a limited review budget.

The [0.17 experiments](docs/results.md#017--changing-witnesses-review-effort-and-worker-loss) test roster changes, the cost of reconsidering evidence and recovery without naming the next worker.

The [0.16 experiments](docs/results.md#016--delayed-objections-and-interrupted-recovery) examine when missing information should block a decision, a transfer or a fresh service binding.

The [0.15 experiments](docs/results.md#015--independent-routes-off-site-replay-and-human-attention) test two discovery paths, negotiated compatibility, off-site recovery and attention budgets in populations of up to 10,000 modules.

The [0.14 experiments](docs/results.md#014--routed-discovery-resilient-purchases-and-changing-implementations) cover routed discovery, leases that survive a site loss, Linux–Genode generations and recovery after combined failures.

These are laboratory prototypes. The draft includes goals that have not been implemented. Each result should identify its workload, evidence and limits. Use disposable test resources.

## License

Original MAD material in this repository is dedicated to the public domain under [CC0 1.0 Universal](LICENSE). External research, operating systems, toolchains and drivers retain their respective licenses.
