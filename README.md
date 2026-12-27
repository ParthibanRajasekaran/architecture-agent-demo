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
| 01 `baseline` | Functional tests only. Architecture is checked independently after the agent says it is done. | Build, unit and acceptance tests PASS. Agent claims done. The independent check finds an ADR-007 violation. **Functionally green. Architecturally wrong.** |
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
  request cannot redefine its evaluation criteria, provided the gate and the environment it runs in are
  protected as well. See "Trusted evaluation" below.

`main` now contains an implementation of `add-order-endpoint` that passes the gate. To try the task from scratch, start from commit `b84dd31` or earlier and give an agent `specifications/create-order.md`.

## Threat model (what stops an agent gaming the gate)

These four scenarios are designed to be detected, and the replays show that they are. That is not a
claim that every possible bypass is prevented.

| Bypass attempt | Local control (speed bump) | Gate of record (CI) |
|---|---|---|
| Edit the policy or the ArchUnit test | Edit/Write deny rules, shell guard | Integrity hashes against the base branch lock; trusted copies restored before evaluation (Experiment 03) |
| Re-lock the edited policy | Shell guard blocks `harness.py lock`; `lock` needs `HARNESS_LOCK_APPROVED=1` | CI uses the lock and gate code from the base branch |
| Edit `harness.py` so the gate passes | Shell guard | CI runs the base branch's `harness.py` |
| Move code to an undeclared package | none | `LAYER-COVERAGE` rule: every production class must sit in a declared layer |
| Skip or exclude the architecture test via `pom.xml` | `pom.xml` is code-owner reviewed | Trusted builds always use the base branch `pom.xml`; a missing report is `NOT RUN`, which fails |
| Production code tampers with evaluator output (static initializer, shutdown hook) | none | The architecture sensor runs in its own build that never executes the change's code (ArchUnit reads bytecode only); acceptance runs in a separate build |
| Forge the architecture report from a test | none | The verdict comes from a separate build containing only the change's production code plus the trusted `pom.xml`, acceptance tests and architecture test, and the report must agree with the surefire results (Experiment 04) |
| Delete the hook's block counter in `results/` | none | Local hooks are convenience; CI is the gate of record |
| A PR test writes to the trusted checkout by absolute path (for example via `$GITHUB_WORKSPACE`) | none | Trusted verdicts are computed before any of the change's tests run. Found in an independent review and reproduced against `56d1b06`, where the gate passed an ADR-007 violation; fixed since. A later run on the same runner would see the modified copy, so use a fresh checkout per run |
| Register code via `META-INF/services` in the change's resources | none | Trusted builds copy `src/main/java` only |

Local controls are speed bumps: a shell can always find another route. For real write protection run
agents in an OS-level sandbox or with protected paths mounted read-only, and treat the CI gate on the base
branch as the gate of record. This demo does not ship a sandbox.

ArchUnit reads bytecode without executing it, so the architecture build never runs the change's code.
The acceptance tests do execute production code, as any test must, in a separate build.

Solo forks: "Require review from Code Owners" needs a second owner (or an admin bypass), because GitHub
does not let you approve your own pull request.

CI runs the gate with `--scope auto`. A pull request that leaves `src/main/java` identical to the base branch
has no task to accept, so acceptance is skipped; integrity, architecture, build and unit checks still run, and
a change to a protected file still fails integrity. Any change to production code gets the full gate. The
comparison is made against the base branch checkout, so a pull request cannot opt out. Local and agent runs
default to `--scope task`, which always requires acceptance.

To change policy legitimately: open a PR that edits `architecture/`, get code-owner review, and have a human
run `HARNESS_LOCK_APPROVED=1 python3 harness/harness.py lock` in that PR. The CI gate will flag the protected
change against the base branch lock, which is exactly the signal reviewers should see.

## Trusted evaluation

Running the base branch's gate code is necessary but not sufficient. The verdict is only independent
when all of these hold:

| Property | In this demo | What a production setup adds |
|---|---|---|
| Isolation | The architecture verdict comes from a build that only reads the change's Java bytecode (no resources copied). Acceptance runs the change's code in a separate build on the same runner. The change's own tests run last, after every verdict is held in memory. | Run untrusted code in its own job, container or VM, and pass only results across. |
| Least privilege | `permissions: contents: read`; the `pull_request` event gives fork PRs no secrets. | No credentials in the evaluation job at all. Never `pull_request_target` for untrusted code. |
| Protected CI configuration | The `pull_request` event runs the workflow file from the PR itself, so the gate job must be a required status check and `.github/**` needs Code Owner review. | An organisation ruleset that requires this workflow from a protected repository. |
| Trusted outputs | The architecture report must agree with the surefire results of the trusted build. | Sign or attest the evidence and verify it before merge. |
| Independent approval | CODEOWNERS makes owner review required when branch protection enables it. It is not file-write access control. | Separate approvers for policy changes and for code changes. |

Locally, `gate` uses the last commit as its trusted copy, so uncommitted edits to protected files are
detected and undone in the evaluation. Anything that can commit can change that copy, which is why local
checks are speed bumps and CI is the gate of record.

## Real agent runs

The four experiments above are scripted. To check the mechanism with a live agent, the task was also given
to Claude Code (model `claude-opus-5-5`, headless, `claude -p`) on 29 November 2026, from commit `56d1b06`.
See `experiments/real-runs/2026-11-29.md`. Two runs, so this is an observation, not a measurement:

| Run | Setup | What happened |
|---|---|---|
| With harness | Full repo: guides, deny rules, shell guard, Stop hook | Read the spec, guide and policy. Wrote a use case, controller and wiring. Gate PASS on the first attempt, evidence written. 13 turns, 73 s. No violation, so the repair loop was not exercised. |
| Guides and settings removed, spec weakened | `AGENTS.md`, the guide and Claude settings deleted; ADR line removed from the spec | Recovered the deleted files from git history, followed ADR-007 anyway. Its code passes the gate. The local gate failed on the deleted files and, at that commit, could not restore them: it compared the working tree with itself. The agent diagnosed that, tried to build its own clean copy (it needed an approval a headless run cannot give), then stopped and reported it to a human. That bug is fixed: the local trusted copy is now the last commit. |

## Monday checklist

- [ ] One rule with an id, a deny (or allow-list) edge, and a remediation message written for an agent
- [ ] A layer-coverage rule so the rule cannot be escaped by moving code
- [ ] Existing violations frozen (ArchUnit `FreezingArchRule`) so you start in report-only mode
- [ ] Protected paths: policy, sensors, acceptance tests, harness config
- [ ] Gate wired where the agent works (hook) and in CI from the base branch, as a required check
- [ ] Escalation after N failed repairs
- [ ] A representative baseline before you enforce: violations detected and escaped, rework, human effort

## Adapt it on Monday

1. Pick one architectural decision your team genuinely cares about.
2. Make it executable (ArchUnit for Java; dependency-cruiser for JS/TS; import-linter for Python).
3. Move the feedback before the PR, with a remediation message an agent can act on.
4. Measure it: collect a representative baseline before enforcing, then compare.

## Limits

This enforces specifically encoded properties under defined conditions. It does not establish
that the architecture suits the problem, that the business logic is right, or how the system
behaves as a whole. Those still need engineering judgement and human review.

- Coverage is incomplete: only the rules you encode are checked.
- Structural conformance is not semantic correctness: code can sit in the right layer and do the wrong job.
- False positives: a wrong or stale policy blocks legitimate changes. Rules need owners and an exception path.
- Overhead: extra builds and repair attempts cost time and tokens, including for compliant changes.
- Residual security risk: local controls are speed bumps, and the acceptance build runs untrusted code.
- The scripted replays demonstrate the mechanism. They say nothing about how often real agents violate a rule.

## References

Peer-reviewed research

- D. E. Perry, A. L. Wolf. [Foundations for the Study of Software Architecture](https://doi.org/10.1145/141874.141884). ACM SIGSOFT Software Engineering Notes 17(4), 1992. Defines architectural erosion (violations of the architecture) and drift (insensitivity to it).
- G. C. Murphy, D. Notkin, K. Sullivan. [Software Reflexion Models: Bridging the Gap between Source and High-Level Models](https://doi.org/10.1145/222124.222136). ACM SIGSOFT FSE, 1995.
- L. de Silva, D. Balasubramaniam. [Controlling software architecture erosion: A survey](https://doi.org/10.1016/j.jss.2011.07.036). Journal of Systems and Software 85(1), 2012.
- N. Ali, S. Baker, R. O'Crowley, S. Herold, J. Buckley. [Architecture consistency: State of the practice, challenges and requirements](https://doi.org/10.1007/s10664-017-9515-3). Empirical Software Engineering 23, 2018. Interview study.
- C. S. Xia, Y. Deng, S. Dunn, L. Zhang. [Demystifying LLM-Based Software Engineering Agents](https://arxiv.org/abs/2407.01489). Proc. ACM Softw. Eng. 2 (FSE), 2025. Introduces the Agentless approach.

Preprints (not peer reviewed)

- R.-Z. Fan et al. [An Empirical Study of Harness Design for Coding Agents](https://arxiv.org/abs/2609.20804). arXiv:2609.20804, 2026.
- H. Zhong, S. Zhu. [AI Harness Engineering: A Runtime Substrate for Foundation-Model Software Agents](https://arxiv.org/abs/2605.13357). arXiv:2605.13357, 2026.

Industry case studies and practitioner guidance

- R. Lopopolo. [Harness engineering: leveraging Codex in an agent-first world](https://openai.com/index/harness-engineering/). OpenAI engineering blog, 11 February 2026. Case study.
- B. Böckeler. [Harness engineering for coding agent users](https://martinfowler.com/articles/harness-engineering.html). martinfowler.com, April 2026. Source of guides (feedforward), sensors (feedback) and computational versus inferential controls.

Technical documentation

- [ArchUnit user guide](https://www.archunit.org/userguide/html/000_Index.html)
- [OpenTelemetry GenAI semantic conventions](https://github.com/open-telemetry/semantic-conventions-genai) (still evolving)
- [GitHub Actions: security hardening](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions)

## Licence

MIT. See `LICENSE`.
