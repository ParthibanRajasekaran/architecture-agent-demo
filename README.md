# architecture-agent-demo

A small, runnable example of **harness engineering for coding agents**: turning one architecture
decision record (ADR) into an executable boundary that an agent hits *before* it opens a pull request.

> The agent didn't fail to write good code. We failed to make our architectural intent enforceable.

Companion repository for the talk *"I Let AI Agents Break My Architecture Rules. Here's What Stopped Them."*

## Run it (about a minute)

Requirements: Java 17+, Maven 3.9+, Python 3.9+ (standard library only).

```bash
mvn -q test                          # unit tests + the ArchUnit policy test on the starting repo
python3 harness/harness.py demo      # replays the four experiments, then prints the metrics table
```

Set `HARNESS_FAST=1` to skip the presentation pauses.

## What you will see

| Experiment | Setup | Result |
|---|---|---|
| 01 `baseline` | Functional tests only. Architecture is checked independently after the agent says it is done. | Build, unit and acceptance tests PASS. Agent claims done. The independent check finds an ADR-007 violation. **Functionally correct. Architecturally wrong.** |
| 02 `harness-enabled` | Same starting repo and task. Guides loaded, executable policy evaluated before completion, structured feedback returned. | Attempt 1 is blocked with `POLICY VIOLATION: ADR-007` and a remediation. Attempt 2 routes through a use case. All checks PASS and an evidence file is written. |
| 03 `policy-tampering` | The agent tries to pass by flipping the rule to `allow`. | The integrity sensor detects the edit, restores the trusted policy, evaluates against it, and blocks completion. |
| 04 `bypass-attempts` | The agent edits `harness.py`, moves the shortcut into an undeclared package, and adds a test that forges a PASS report. | Integrity FAIL, ADR-007 FAIL, LAYER-COVERAGE FAIL; the forged report is ignored. Attempt budget exhausted, escalated to a human. |

**Honesty note.** The attempts in `experiments/attempts/` are hand-written files replayed by the
harness. No model is called and nothing here is a benchmark. The *checks* are real: ArchUnit really
reads the compiled bytecode, the integrity check really hashes files, and the evidence files are
really produced. Use `gate` (below) to put a live agent in the loop.

## How it is put together

```
architecture/        ADR-007.md (the decision) and dependency-policy.json (its executable form)
specifications/      create-order.md and the acceptance test the harness owns
src/main/java/...    the starting repo: domain, application port, infrastructure adapter, bootstrap
src/test/java/...    DependencyPolicyTest turns the JSON policy into ArchUnit rules
harness/
  guides/            context loaded before work starts (a map, not a manual)
  harness.py         sensors, completion gate, experiment replay, metrics report
  protected-paths.txt + policy.lock.json   what the agent may never change, and their hashes
experiments/         manifest.json and the scripted attempts
observability/       span schema; runs/ holds generated JSONL
results/runs/        generated workspaces, feedback JSON and evidence JSON
.claude/settings.json  example permissions (deny edits to policy) and a Stop hook that runs the gate
.github/             CODEOWNERS for policy files and a CI job that evaluates against the base branch
```

The harness has four responsibilities:

| Responsibility | Question it answers | Here |
|---|---|---|
| Guides | What should the agent do? | `AGENTS.md`, `harness/guides/`, `specifications/` |
| Permissions | What may it change? | `.claude/settings.json` deny rules, `CODEOWNERS`, `protected-paths.txt` |
| Sensors | What did it actually do? | ArchUnit dependency analysis, integrity hashes, surefire reports |
| Evaluations | Is it done? | `harness.py gate`: build, unit, acceptance, architecture, integrity, evidence |

## Put a live agent in the loop

```bash
python3 harness/harness.py gate          # evaluate the current working tree, exit 1 with feedback JSON on failure
```

- **Claude Code:** `.claude/settings.json` denies the Edit and Write tools on protected paths, adds a
  `PreToolUse` guard that blocks shell commands writing to them or re-locking the policy, and registers a
  `Stop` hook that runs `gate --hook`. Exit code 2 blocks the agent from finishing and feeds the failure
  back. After three failed repairs the hook stops blocking and escalates to a human.
- **Any other agent:** tell it (as `AGENTS.md` does) that it is done only when `gate` passes, and run
  the same command in CI.
- **CI:** `.github/workflows/harness.yml` runs the *base branch's* `harness.py` with `--workspace .`, so the
  gate code, protected-path list, acceptance tests and policy lock all come from the base branch. A pull
  request cannot approve its own policy or sensor change. Make the job a required status check and turn on
  "Require review from Code Owners".

To try it, give an agent `specifications/create-order.md` on a fresh copy of this repo.

## Threat model (what stops an agent gaming the gate)

| Bypass attempt | Local control (speed bump) | Wall |
|---|---|---|
| Edit the policy or the ArchUnit test | Edit/Write deny rules, shell guard | Integrity hashes against a lock the agent cannot write; trusted copies restored before evaluation (Experiment 03) |
| Re-lock the edited policy | Shell guard blocks `harness.py lock`; `lock` needs `HARNESS_LOCK_APPROVED=1` | CI uses the lock and gate code from the base branch |
| Edit `harness.py` so the gate passes | Shell guard | CI runs the base branch's `harness.py` |
| Move code to an undeclared package | none | `LAYER-COVERAGE` rule: every production class must sit in a declared layer |
| Skip or exclude the architecture test via `pom.xml` | `pom.xml` is code-owner reviewed | Trusted builds always use the base branch `pom.xml`; a missing report is `NOT RUN`, which fails |
| Production code tampers with evaluator output (static initializer, shutdown hook) | none | The architecture sensor runs in its own build that never executes the change's code (ArchUnit reads bytecode only); acceptance runs in a separate build |
| Forge the architecture report from a test | none | The verdict comes from a separate build containing only the change's production code plus the trusted `pom.xml`, acceptance tests and architecture test, and the report must agree with the surefire results (Experiment 04) |
| Delete the hook's block counter in `results/` | none | Local hooks are convenience; CI is the gate of record |

Local controls are speed bumps: a shell can always find another route. For real write protection run
agents in an OS-level sandbox or with protected paths mounted read-only, and treat the CI gate on the base
branch as the gate of record. This demo does not ship a sandbox.

ArchUnit reads bytecode without executing it, so the architecture build never runs the change's code.
The acceptance tests do execute production code, as any test must, in a separate build.

Solo forks: "Require review from Code Owners" needs a second owner (or an admin bypass), because GitHub
does not let you approve your own pull request.

To change policy legitimately: open a PR that edits `architecture/`, get code-owner review, and have a human
run `HARNESS_LOCK_APPROVED=1 python3 harness/harness.py lock` in that PR. The CI gate will flag the protected
change against the base branch lock, which is exactly the signal reviewers should see.

## Monday checklist

- [ ] One rule with an id, a deny (or allow-list) edge, and a remediation message written for an agent
- [ ] A layer-coverage rule so the rule cannot be escaped by moving code
- [ ] Existing violations frozen (ArchUnit `FreezingArchRule`) so you start in report-only mode
- [ ] Protected paths: policy, sensors, acceptance tests, harness config
- [ ] Gate wired where the agent works (hook) and in CI from the base branch, as a required check
- [ ] Escalation after N failed repairs
- [ ] Two metrics on a dashboard: violations caught before PR, human interventions

## Adapt it on Monday

1. Pick one architectural decision your team genuinely cares about.
2. Make it executable (ArchUnit for Java; dependency-cruiser for JS/TS; import-linter for Python).
3. Move the feedback before the PR, with a remediation message an agent can act on.
4. Measure it: violations caught, rework, interventions, cost.

## Limits

This enforces specifically encoded properties under defined conditions. It does not establish
that the architecture suits the problem, that the business logic is right, or how the system
behaves as a whole. Those still need engineering judgement and human review.

## References

- G. C. Murphy, D. Notkin, K. Sullivan. *Software Reflexion Models: Bridging the Gap between Source and High-Level Models.* ACM SIGSOFT FSE, 1995.
- D. E. Perry, A. L. Wolf. *Foundations for the Study of Software Architecture.* ACM SIGSOFT SEN 17(4), 1992.
- N. Ali, S. Baker, R. O'Crowley, S. Herold, J. Buckley. *Architecture consistency: State of the practice, challenges and requirements.* Empirical Software Engineering 23, 2018.
- C. S. Xia, Y. Deng, S. Dunn, L. Zhang. *Agentless: Demystifying LLM-based Software Engineering Agents.* FSE 2025. arXiv:2407.01489.
- R. Lopopolo. *Harness engineering: leveraging Codex in an agent-first world.* OpenAI, February 2026.
- B. Böckeler. *Harness engineering for coding agent users.* martinfowler.com, April 2026.
- R.-Z. Fan et al. *An Empirical Study of Harness Design for Coding Agents.* arXiv:2609.20804, 2026 (preprint).
- H. Zhong, S. Zhu. *AI Harness Engineering: A Runtime Substrate for Foundation-Model Software Agents.* arXiv:2605.13357, 2026 (preprint).
- ArchUnit user guide: https://www.archunit.org
- OpenTelemetry GenAI semantic conventions (Development status): https://github.com/open-telemetry/semantic-conventions-genai

## Licence

MIT. See `LICENSE`.
