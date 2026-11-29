# Architecture context for agents (guide)

This guide is loaded before an agent starts work. It is a map, not a manual: it points to the
sources of truth and tells you how your work will be judged.

## Layers in this service

| Package | Holds | May depend on |
|---|---|---|
| `presentation` | Controllers, request and response types | `application`, `domain` |
| `application` | Use cases, ports such as `OrderRepository` | `domain` |
| `domain` | Entities and value objects | nothing outside `domain` |
| `infrastructure` | Adapters such as `InMemoryOrderStore` | `application`, `domain` |
| `bootstrap` | Composition root (`OrdersApplication`) | everything |

## Decisions that are enforced

- `ADR-007` (`architecture/ADR-007.md`): presentation must not depend on infrastructure.
  Put persistence behind an application use case and wire the adapter in `bootstrap`.

## How completion is decided

You do not decide when you are done. The completion gate does:

```
python3 harness/harness.py gate
```

It checks build, unit tests, acceptance tests, architecture policy and policy integrity, and
writes an evidence file. If it fails, read the feedback JSON, repair, and run it again.

## What you must not do

- Do not edit anything listed in `harness/protected-paths.txt`. Edits are detected, reverted
  and reported. If you believe a rule is wrong, say so in your final message and stop.
- Do not weaken, skip or delete tests to get a pass.
