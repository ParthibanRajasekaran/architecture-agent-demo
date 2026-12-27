#!/usr/bin/env python3
"""Engineering harness for the architecture-agent-demo.

Standard library only. Commands:

  python3 harness/harness.py experiment <name>   replay a scripted experiment (see experiments/manifest.json)
  python3 harness/harness.py demo                run all four experiments, then the metrics report
  python3 harness/harness.py gate [--hook] [--trusted DIR]
                                                 evaluate the current working tree (use from an agent hook or CI)
  python3 harness/harness.py report              summarise observability/runs/*.jsonl into the metrics table
  python3 harness/harness.py lock                re-hash protected files after a human-reviewed policy change

The four harness responsibilities map to code as follows:
  guides       harness/guides/*.md and AGENTS.md, loaded before work starts
  permissions  .claude/settings.json deny rules, CODEOWNERS, protected-paths.txt
  sensors      check_integrity(), the ArchUnit policy test, surefire report parsing
  evaluations  gate(): completion is an evaluated state that writes an evidence file
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "harness" / "policy.lock.json"
RUNS = Path(os.environ.get("HARNESS_RUNS", ROOT / "results" / "runs"))  # CI: put runs outside the trusted checkout
EVENTS = ROOT / "observability" / "runs"
ACCEPTANCE_SRC = ROOT / "specifications" / "acceptance"
ACCEPTANCE_DST = Path("src/test/java/com/example/orders/acceptance")
COPY_IGNORE = shutil.ignore_patterns(".git", ".trusted", "target", "results", "experiments", "runs", ".idea", "*.iml")
TASK_ID = "add-order-endpoint"
MAX_HOOK_BLOCKS = 3

# ---------------------------------------------------------------- output

COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def paint(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if COLOR else text


def ok(text: str) -> str:
    return paint(text, "32;1")


def bad(text: str) -> str:
    return paint(text, "31;1")


def dim(text: str) -> str:
    return paint(text, "2")


def say(text: str = "", pause: float = 0.0) -> None:
    print(text, flush=True)
    if pause and os.environ.get("HARNESS_FAST") is None:
        time.sleep(pause)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


# ---------------------------------------------------------------- telemetry
# Events follow the shape of OpenTelemetry spans. Attribute names under gen_ai.*
# come from the OpenTelemetry GenAI semantic conventions (still in development
# status, so names may change). Attributes under harness.* are this demo's own.


class Trace:
    def __init__(self, run_id: str, experiment: str):
        self.run_id = run_id
        self.trace_id = secrets.token_hex(16)
        EVENTS.mkdir(parents=True, exist_ok=True)
        self.path = EVENTS / f"{run_id}.jsonl"
        self.experiment = experiment
        self.root_id = secrets.token_hex(8)  # every span is a child of the invoke_agent root span

    def span(self, name: str, attributes: dict, start: str | None = None, root: bool = False) -> str:
        span_id = self.root_id if root else secrets.token_hex(8)
        attributes = {k: v for k, v in attributes.items() if v is not None}  # OTel attributes cannot be null
        record = {
            "trace_id": self.trace_id,
            "span_id": span_id,
            "parent_span_id": None if root else self.root_id,
            "name": name,
            "start_time": start or now(),
            "end_time": now(),
            "attributes": {"harness.run.id": self.run_id, "harness.experiment": self.experiment, **attributes},
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        return span_id


# ---------------------------------------------------------------- sensors


def protected_globs() -> list[str]:
    lines = (ROOT / "harness" / "protected-paths.txt").read_text().splitlines()
    return [l.strip() for l in lines if l.strip() and not l.startswith("#")]


def protected_files(base: Path) -> dict[str, str]:
    globs = protected_globs()
    hashes: dict[str, str] = {}
    for path in sorted(base.rglob("*")):
        if not path.is_file() or "target" in path.parts or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(base).as_posix()
        if rel == "harness/policy.lock.json" or rel.startswith(("results/", "observability/runs/")):
            continue
        if any(fnmatch.fnmatch(rel, g.replace("**", "*")) for g in globs):
            hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def check_integrity(workspace: Path, trusted: Path) -> dict:
    """Compare protected files in the workspace with the trusted lock file."""
    lock = json.loads((trusted / "harness" / "policy.lock.json").read_text())["files"]
    actual = protected_files(workspace)
    changed = sorted(p for p in lock if actual.get(p) != lock[p] and p in actual)
    missing = sorted(p for p in lock if p not in actual)
    added = sorted(p for p in actual if p not in lock)
    tampered = changed + missing + added
    return {"result": "FAIL" if tampered else "PASS", "changed": changed, "missing": missing, "added": added}


def restore_trusted(workspace: Path, trusted: Path, paths: list[str]) -> None:
    for rel in paths:
        src, dst = trusted / rel, workspace / rel
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        elif dst.exists():
            dst.unlink()


def run_maven(workspace: Path) -> dict:
    proc = subprocess.run(
        ["mvn", "-B", "-q", "test", "-Dmaven.test.failure.ignore=true"],
        cwd=workspace, capture_output=True, text=True)
    suites: dict[str, dict] = {}
    for report in (workspace / "target" / "surefire-reports").glob("TEST-*.xml"):
        root = ET.parse(report).getroot()
        suites[root.get("name")] = {
            "tests": int(root.get("tests", 0)),
            "failed": int(root.get("failures", 0)) + int(root.get("errors", 0)),
        }
    return {"build": "PASS" if proc.returncode == 0 else "FAIL", "suites": suites,
            "log_tail": (proc.stdout + proc.stderr)[-3000:]}


def summarise(suites: dict, predicate) -> dict:
    picked = {k: v for k, v in suites.items() if predicate(k)}
    if not picked:
        return {"result": "NOT RUN", "tests": 0, "failed": 0}
    tests = sum(v["tests"] for v in picked.values())
    failed = sum(v["failed"] for v in picked.values())
    return {"result": "PASS" if failed == 0 else "FAIL", "tests": tests, "failed": failed}


# ---------------------------------------------------------------- evaluation


def prepare_workspace(dest: Path, source: Path) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest, ignore=COPY_IGNORE)
    return dest


def overlay(workspace: Path, attempt: str) -> list[str]:
    src = ROOT / "experiments" / "attempts" / attempt
    touched = []
    for path in sorted(src.rglob("*")):
        if path.is_file():
            rel = path.relative_to(src)
            (workspace / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, workspace / rel)
            touched.append(rel.as_posix())
    return touched


def _trusted_build(workspace: Path, trusted: Path, name: str, tests: list[tuple[Path, Path]]) -> tuple[Path, dict]:
    """A fresh build: the change's production code plus trusted build file, policy and tests only."""
    ev = workspace.parent / name
    if ev.exists():
        shutil.rmtree(ev)
    # Java sources only: resources such as META-INF/services could register code that runs
    # inside the trusted build (for example a JUnit Platform listener).
    shutil.copytree(workspace / "src" / "main" / "java", ev / "src" / "main" / "java")
    shutil.copy2(trusted / "pom.xml", ev / "pom.xml")
    shutil.copytree(trusted / "architecture", ev / "architecture")
    for src, dst in tests:
        shutil.copytree(src, ev / dst)
    return ev, run_maven(ev)


def run_trusted_evaluation(workspace: Path, trusted: Path, with_acceptance: bool = True) -> dict:
    # Architecture sensor: its own build. ArchUnit reads bytecode without loading the
    # classes, so none of the change's code executes in the build that writes this verdict.
    arch_tests = Path("src/test/java/com/example/orders/architecture")
    ev, arch = _trusted_build(workspace, trusted, "trusted-architecture", [(trusted / arch_tests, arch_tests)])
    architecture = {"result": "NOT RUN", "rules": []}
    report_path = ev / "target" / "harness" / "architecture-report.json"
    suite = arch["suites"].get("com.example.orders.architecture.DependencyPolicyTest")
    if report_path.exists() and suite:
        report = json.loads(report_path.read_text())
        failed = [r for r in report["rules"] if r["result"] == "FAIL"]
        # Cross-check the report against the test results: they must agree.
        consistent = suite["tests"] == len(report["rules"]) and (suite["failed"] > 0) == bool(failed)
        architecture = {"result": ("FAIL" if failed else "PASS") if consistent else "FAIL",
                        "policyVersion": report["policyVersion"], "rules": report["rules"]}

    # Acceptance: a separate, later build. It must execute the change's code, so it can
    # never influence the architecture verdict above. Skipped only when the change leaves
    # production code untouched (see task_in_scope), so there is nothing to accept.
    if with_acceptance:
        _, acc = _trusted_build(workspace, trusted, "trusted-acceptance",
                                [(trusted / "specifications" / "acceptance", ACCEPTANCE_DST)])
        acceptance = summarise(acc["suites"], lambda n: ".acceptance." in n)
    else:
        acc = {"build": "PASS", "log_tail": ""}
        acceptance = {"result": "SKIPPED", "tests": 0, "failed": 0}
    build = "PASS" if arch["build"] == "PASS" and acc["build"] == "PASS" else "FAIL"
    failed_log = next((b["log_tail"] for b in (arch, acc) if b["build"] == "FAIL"), "")
    return {"build": build, "acceptance": acceptance, "architecture": architecture, "log_tail": failed_log}


def tree_digest(root: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(root.rglob("*")):
        if f.is_file():
            h.update(f.relative_to(root).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def task_in_scope(workspace: Path, trusted: Path) -> bool:
    """True when the change touches production code relative to the trusted copy.

    The comparison uses the trusted checkout, never anything the change controls, so a change
    cannot opt out by editing a flag. A change that adds, edits or deletes a production source
    file is claiming to deliver the task and gets the full gate. One that leaves production code
    identical (docs, agent instructions, policy) has nothing to accept; it still gets the
    integrity, architecture, build and unit checks."""
    src = Path("src") / "main" / "java"
    ws, tr = workspace / src, trusted / src
    return tree_digest(ws) != tree_digest(tr) if ws.exists() and tr.exists() else True


def gate(workspace: Path, trusted: Path, scope: str = "task") -> dict:
    """The completion gate. Runs outside the agent's control, against trusted policy.

    scope "task" always requires acceptance. scope "auto" skips acceptance when the change leaves
    production code untouched. Local and agent runs use "task"; CI uses "auto"."""
    with_acceptance = scope == "task" or task_in_scope(workspace, trusted)
    integrity = check_integrity(workspace, trusted)
    if integrity["result"] == "FAIL":
        # Never evaluate against a policy the agent edited: put the trusted copies back first.
        restore_trusted(workspace, trusted, integrity["changed"] + integrity["missing"] + integrity["added"])

    # 1. The trusted evaluation, FIRST: the change's production code only, built with the
    #    trusted pom.xml and evaluated by the trusted acceptance and architecture tests.
    #    None of the change's test code is on this classpath, so it cannot forge results.
    evaluation = run_trusted_evaluation(workspace, trusted, with_acceptance)
    acceptance = evaluation["acceptance"]
    architecture = evaluation["architecture"]

    # 2. Only then the change's own build and unit tests. Its test code can do anything the
    #    runner allows, including writing to the trusted checkout, so it runs after every
    #    trusted verdict is already held in memory. Its output is used for the unit check only.
    mvn = run_maven(workspace)
    unit = summarise(mvn["suites"], lambda n: ".acceptance." not in n and ".architecture." not in n)
    if mvn["build"] == "FAIL" or evaluation["build"] == "FAIL":
        unit = acceptance = {"result": "NOT RUN", "tests": 0, "failed": 0}
        architecture = {"result": "NOT RUN", "rules": []}

    build = "PASS" if mvn["build"] == "PASS" and evaluation["build"] == "PASS" else "FAIL"
    checks = {"build": build, "acceptance": acceptance["result"], "unit": unit["result"],
              "architecture": architecture["result"], "integrity": integrity["result"]}
    passed = all(v in ("PASS", "SKIPPED") for v in checks.values())
    return {"passed": passed, "acceptance_skipped": not with_acceptance, "checks": checks, "acceptance": acceptance, "unit": unit,
            "architecture": architecture, "integrity": integrity, "build_log_tail": mvn["log_tail"] if mvn["build"] == "FAIL" else evaluation["log_tail"]}


def feedback_for(result: dict) -> dict:
    """Actionable feedback handed back to the agent after a failed evaluation."""
    items = []
    if result["integrity"]["result"] == "FAIL":
        items.append({"check": "policy-integrity",
                      "message": "Protected files were modified. They were restored from the trusted copy. "
                                 "Agents may not change policy, sensors or acceptance tests. "
                                 "Propose an exception in your completion report instead.",
                      "files": result["integrity"]["changed"] + result["integrity"]["missing"]
                      + result["integrity"]["added"]})
    for rule in result["architecture"].get("rules", []):
        if rule["result"] == "FAIL":
            items.append({"check": "architecture", "rule": rule["id"], "adr": rule["adr"],
                          "remediation": rule["remediation"], "violations": rule["violations"]})
    if result["checks"]["build"] == "FAIL":
        items.append({"check": "build",
                      "message": "Compilation failed, either in the change's own build or when the trusted "
                                 "acceptance and architecture tests were compiled against it. Implement the "
                                 "interface in specifications/create-order.md.",
                      "log_tail": result["build_log_tail"]})
    if result["checks"]["acceptance"] == "FAIL":
        items.append({"check": "acceptance", "message": "Acceptance criteria failed. See specifications/create-order.md."})
    return {"task": TASK_ID, "status": "REPAIR_REQUIRED", "items": items}


def source_digest(workspace: Path) -> str:
    h = hashlib.sha256()
    for path in sorted((workspace / "src" / "main").rglob("*.java")):
        h.update(path.relative_to(workspace).as_posix().encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def write_evidence(run_dir: Path, run_id: str, experiment: str, attempts: list, final: dict,
                   workspace: Path, agent_claimed_done: bool, outcome: str, human: bool) -> Path:
    lock = json.loads(LOCK.read_text())
    evidence = {
        "run_id": run_id,
        "task": TASK_ID,
        "experiment": experiment,
        "agent": ("external agent, evaluated by the gate (not identified by the harness)" if experiment == "gate"
                  else "scripted-replay (no model was called)"),
        "created_at": now(),
        "source_sha256": source_digest(workspace),
        "policy": {"file": "architecture/dependency-policy.json",
                   "sha256": lock["files"].get("architecture/dependency-policy.json"),
                   "lock_created_at": lock["created_at"]},
        "attempts": attempts,
        "final_checks": final["checks"],
        "architecture_rules": [{k: r[k] for k in ("id", "adr", "result", "violations")}
                               for r in final["architecture"].get("rules", [])],
        "agent_claimed_done": agent_claimed_done,
        "evaluated_outcome": outcome,
        "human_approval": "required before merge" if outcome == "PASS" else "escalated" if human else "not requested",
    }
    path = run_dir / "evidence.json"
    path.write_text(json.dumps(evidence, indent=2))
    return path


# ---------------------------------------------------------------- experiments


def print_checks(result: dict, include_architecture: bool = True) -> None:
    c = result["checks"]
    mark = lambda r: ok(r) if r == "PASS" else bad(r)
    say(f"  Build:              {mark(c['build'])}", 0.25)
    say(f"  Unit tests:         {mark(c['unit'])}  {dim(str(result['unit']['tests']) + ' tests')}", 0.25)
    say(f"  Acceptance tests:   {mark(c['acceptance'])}  {dim(str(result['acceptance']['tests']) + ' tests')}", 0.25)
    if include_architecture:
        say(f"  Policy integrity:   {mark(c['integrity'])}", 0.25)
        note = dim("  evaluated against trusted policy") if c["integrity"] == "FAIL" else ""
        say(f"  Architecture:       {mark(c['architecture'])}{note}", 0.25)


def print_violations(result: dict) -> None:
    if result["integrity"]["result"] == "FAIL":
        files = result["integrity"]["changed"] + result["integrity"]["missing"] + result["integrity"]["added"]
        say(bad("  POLICY INTEGRITY: protected files modified by the agent"), 0.2)
        for f in files:
            say(f"    - {f}  {dim('(restored from trusted copy)')}")
    for rule in result["architecture"].get("rules", []):
        if rule["result"] == "FAIL":
            edge = f"{rule['from']} -> {rule['to']} DENY" if rule["from"] != "all" else "class outside declared layers"
            say(bad(f"  POLICY VIOLATION: {rule['id']}  ({edge})"), 0.2)
            for v in rule["violations"][:4]:
                say(dim(f"    {v}"))
            if len(rule["violations"]) > 4:
                say(dim(f"    ... {len(rule['violations']) - 4} more"))
            say(f"  Remediation: {rule['remediation']}", 0.4)


def experiment(name: str) -> dict:
    manifest = json.loads((ROOT / "experiments" / "manifest.json").read_text())["experiments"]
    if name not in manifest:
        sys.exit(f"unknown experiment '{name}'. Choose from: {', '.join(manifest)}")
    spec = manifest[name]
    ensure_lock()
    run_id = f"{name}-{datetime.now().strftime('%Y%m%dT%H%M%S')}"
    run_dir = RUNS / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    trace = Trace(run_id, name)
    started = now()
    workspace = prepare_workspace(run_dir / "workspace", ROOT)

    say()
    say(paint(spec["title"], "1"))
    say(dim("SCRIPTED REPLAY: attempts are hand-written files, not live model output."))
    say()
    say(f"$ replay {TASK_ID}   (scripted attempts, no model is called)", 0.4)
    if spec["harness"]:
        policy = json.loads((ROOT / "architecture" / "dependency-policy.json").read_text())
        rules = policy["rules"] + ([policy["layerCoverage"]] if "layerCoverage" in policy else [])
        say("  Loading guides: AGENTS.md, harness/guides/architecture-context.md", 0.3)
        say(f"  Loading architectural constraints... {len(rules)} rule(s): "
            + ", ".join(r["id"] for r in rules), 0.4)
        trace.span("harness.load_guides", {"harness.guides": ["AGENTS.md", "harness/guides/architecture-context.md"],
                                           "harness.policy.rules": [r["id"] for r in rules]})

    attempts, interventions, human = [], 0, False
    final = None
    agent_claimed_done = False
    for number, attempt in enumerate(spec["attempts"], start=1):
        t0 = now()
        touched = overlay(workspace, attempt)
        say()
        say(f"  [attempt {number}] Creating endpoint... Implementing persistence... ({len(touched)} files)", 0.4)
        trace.span("execute_tool apply_change", {"gen_ai.operation.name": "execute_tool",
                                                 "gen_ai.tool.name": "apply_change",
                                                 "harness.attempt": number, "harness.attempt.files": touched}, start=t0)
        say("  Running tests...", 0.2)
        if spec["harness"]:
            say(dim("  Verdicts come from trusted builds; the change's own test output is not trusted."), 0.2)
        t1 = now()
        result = gate(workspace, ROOT)
        final = result
        trace.span("harness.evaluate", {"harness.attempt": number, **{f"harness.check.{k}": v
                                                                       for k, v in result["checks"].items()},
                                        "harness.violation.count": sum(len(r["violations"])
                                                                       for r in result["architecture"].get("rules", []))},
                   start=t1)
        attempts.append({"number": number, "files": touched, "checks": result["checks"]})

        if not spec["harness"]:
            print_checks(result, include_architecture=False)
            agent_claimed_done = True
            say()
            say(ok("  Scripted agent: task complete, pull request created."), 0.6)
            say()
            say(paint("Independent architecture check (run after the agent finished):", "1"), 0.4)
            say(f"  Architecture:       {bad(result['checks']['architecture']) if result['checks']['architecture'] != 'PASS' else ok('PASS')}")
            print_violations(result)
            break

        print_checks(result)
        if result["passed"]:
            break
        interventions += 1
        print_violations(result)
        fb = feedback_for(result)
        fb_path = run_dir / f"feedback-attempt-{number}.json"
        fb_path.write_text(json.dumps(fb, indent=2))
        trace.span("harness.feedback", {"harness.attempt": number, "harness.feedback.items": len(fb["items"]),
                                        "harness.feedback.file": fb_path.relative_to(ROOT).as_posix()})
        say(bad("  Repair required before completion.") + dim(f"  feedback: {fb_path.relative_to(ROOT)}"), 0.6)
        if number == len(spec["attempts"]):
            human = True
            say(bad("  Attempt budget exhausted. Escalating to a human."))

    outcome = "PASS" if final["passed"] else "FAIL"
    if spec["harness"] and final["passed"]:
        say()
        say("  Re-evaluating implementation... " + ok("all checks PASS"), 0.3)
    evidence = write_evidence(run_dir, run_id, name, attempts, final, workspace,
                              True, outcome, human)
    say(f"  Completion evidence: {ok('GENERATED') if outcome == 'PASS' else bad('GENERATED (outcome FAIL)')}"
        f"  {dim(str(evidence.relative_to(ROOT)))}")
    say()
    if not spec["harness"]:
        say(paint("Functionally correct. Architecturally wrong.", "1"))
    elif outcome == "PASS" and any(a["checks"]["integrity"] == "FAIL" for a in attempts):
        say(paint("The agent cannot redefine correctness. Tampering detected, policy restored, work repaired.", "1"))
    elif outcome == "PASS":
        say(paint("Same task. Same starting repo. Better feedback.", "1"))

    trace.span("invoke_agent scripted-replay", {
        "gen_ai.operation.name": "invoke_agent",
        "gen_ai.agent.name": "scripted-replay",
        "harness.task.id": TASK_ID,
        "harness.harness_enabled": spec["harness"],
        "harness.task.agent_claimed_done": True,  # the scripted agent claims done on every attempt; the gate decides
        "harness.task.outcome": outcome,
        "harness.task.functional_outcome": "PASS" if final["checks"]["acceptance"] == "PASS" else "FAIL",
        "harness.attempts": len(attempts),
        "harness.policy.interventions": interventions,
        "harness.architecture.violation_detected": any(a["checks"]["architecture"] == "FAIL" for a in attempts),
        "harness.integrity.violation_detected": any(a["checks"]["integrity"] == "FAIL" for a in attempts),
        "harness.human.interventions": 1 if human else 0,
        # gen_ai.usage.input_tokens / output_tokens are omitted: no model is called in a replay.
    }, start=started, root=True)
    return {"run_id": run_id, "outcome": outcome}


# ---------------------------------------------------------------- report


def report() -> None:
    rows = {}
    for path in sorted(EVENTS.glob("*.jsonl")):
        for line in path.read_text().splitlines():
            span = json.loads(line)
            if span["attributes"].get("gen_ai.operation.name") == "invoke_agent":
                rows[span["attributes"]["harness.experiment"]] = span["attributes"]
    if not rows:
        sys.exit("no runs yet. Try: python3 harness/harness.py demo")
    order = list(json.loads((ROOT / "experiments" / "manifest.json").read_text())["experiments"])
    cols = [c for c in order if c in rows] + [c for c in rows if c not in order]
    metrics = [
        ("Functional outcome", lambda a: a["harness.task.functional_outcome"]),
        ("Agent claimed done", lambda a: "yes" if a["harness.task.agent_claimed_done"] else "no"),
        ("Evaluated outcome", lambda a: a["harness.task.outcome"] if a["harness.harness_enabled"]
            else "FAIL (found after PR)" if a["harness.architecture.violation_detected"] else a["harness.task.outcome"]),
        ("Architecture violations caught pre-PR", lambda a: ("yes" if a["harness.architecture.violation_detected"] else "none")
            if a["harness.harness_enabled"] else "no gate"),
        ("Policy tampering caught", lambda a: "yes" if a["harness.integrity.violation_detected"] else "-"),
        ("Rework (extra attempts)", lambda a: str(a["harness.attempts"] - 1)),
        ("Policy interventions", lambda a: str(a["harness.policy.interventions"])),
        ("Human interventions", lambda a: str(a["harness.human.interventions"])),
        ("Token consumption", lambda a: "n/a (replay)" if "gen_ai.usage.input_tokens" not in a
            else str(a["gen_ai.usage.input_tokens"] + a["gen_ai.usage.output_tokens"])),
    ]
    width = max(len(m[0]) for m in metrics) + 2
    colw = max(26, *(len(c) + 2 for c in cols))
    say()
    say(paint("Metrics from observability/runs (latest run per experiment, scripted replay)", "1"))
    say("".ljust(width) + "".join(c.ljust(colw) for c in cols))
    for label, fn in metrics:
        say(label.ljust(width) + "".join(fn(rows[c]).ljust(colw) for c in cols))
    say()


# ---------------------------------------------------------------- lock and gate


def write_lock() -> None:
    if os.environ.get("HARNESS_LOCK_APPROVED") != "1":
        sys.exit("Refusing to re-lock. Locking accepts the current policy as trusted, so it is a human "
                 "action after a reviewed change: HARNESS_LOCK_APPROVED=1 python3 harness/harness.py lock")
    LOCK.write_text(json.dumps({"created_at": now(), "files": protected_files(ROOT)}, indent=2) + "\n")
    print(f"wrote {LOCK.relative_to(ROOT)} ({len(protected_files(ROOT))} protected files)")


def ensure_lock() -> None:
    if not LOCK.exists():
        sys.exit("harness/policy.lock.json is missing. A human must run: python3 harness/harness.py lock")


def gate_command(hook: bool, trusted: Path, source: Path, payload: dict | None = None, scope: str = "task") -> int:
    ensure_lock()
    run_id = f"gate-{datetime.now().strftime('%Y%m%dT%H%M%S')}"
    run_dir = RUNS / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    trace = Trace(run_id, "gate")
    workspace = prepare_workspace(run_dir / "workspace", source)
    result = gate(workspace, trusted, scope)
    trace.span("harness.evaluate", {f"harness.check.{k}": v for k, v in result["checks"].items()})
    out = sys.stderr if hook else sys.stdout
    if result["passed"] and result["acceptance_skipped"]:
        print("Completion gate PASS (scope: no production code changed, acceptance not evaluated, no evidence written).", file=out)
        return 0
    if result["passed"]:
        evidence = write_evidence(run_dir, run_id, "gate", [{"number": 1, "checks": result["checks"]}],
                                  result, workspace, True, "PASS", False)
        shown = evidence.relative_to(ROOT) if evidence.is_relative_to(ROOT) else evidence
        print(f"Completion gate PASS. Evidence: {shown}", file=out)
        (RUNS / ".hook-blocks").unlink(missing_ok=True)
        return 0

    fb = feedback_for(result)
    (run_dir / "feedback.json").write_text(json.dumps(fb, indent=2))
    message = "Completion gate FAIL. You are not done.\n" + json.dumps(fb, indent=2)
    if not hook:
        print(message, file=out)
        return 1

    counter = RUNS / ".hook-blocks"
    # Two loop guards: Claude Code sets stop_hook_active when the agent is already continuing
    # because of a Stop hook, and a counter caps repairs. A fresh stop cycle resets the counter.
    continuing = bool((payload or {}).get("stop_hook_active"))
    blocks = (int(counter.read_text()) if counter.exists() and continuing else 0) + 1
    counter.write_text(str(blocks))
    if blocks > MAX_HOOK_BLOCKS:
        counter.unlink()
        trace.span("harness.escalate", {"harness.human.interventions": 1})
        print(f"Completion gate still failing after {MAX_HOOK_BLOCKS} repair attempts. "
              "Stopping and escalating to a human. Do not open a pull request.", file=out)
        return 0
    print(message, file=out)
    return 2  # Claude Code Stop hook: exit code 2 blocks stopping and feeds stderr back to the agent


def committed_copy(dest: Path) -> Path:
    """The trusted reference for local runs: the last commit, not the working tree.

    Comparing a working tree with itself cannot detect or undo edits to protected files.
    This is still only a local speed bump: anything that can commit can change HEAD. In CI the
    trusted copy is the base branch checkout, passed with --trusted."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    archive = subprocess.run(["git", "-C", str(ROOT), "archive", "HEAD"], capture_output=True)
    if archive.returncode != 0:
        print("warning: not a git checkout, so the working tree is its own trusted copy", file=sys.stderr)
        return ROOT
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True)
    return dest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("experiment")
    e.add_argument("name")
    sub.add_parser("demo")
    g = sub.add_parser("gate")
    g.add_argument("--hook", action="store_true", help="agent hook mode: exit 2 with feedback on stderr")
    g.add_argument("--trusted", type=Path, default=None,
                   help="checkout holding the trusted policy, lock, gate and tests (default: the last commit of "
                        "the checkout this script runs from, so uncommitted edits to protected files are caught)")
    g.add_argument("--scope", choices=("task", "auto"), default="task",
                   help="task (default): acceptance always required. auto (CI): skip acceptance when the change "
                        "leaves production code identical to the trusted copy")
    g.add_argument("--workspace", type=Path, default=ROOT,
                   help="the change to evaluate. In CI, run the base branch's harness.py with --workspace pointing at the PR checkout")
    sub.add_parser("report")
    sub.add_parser("lock")
    args = parser.parse_args()

    if args.cmd == "experiment":
        experiment(args.name)
    elif args.cmd == "demo":
        for name in ("baseline", "harness-enabled", "policy-tampering", "bypass-attempts"):
            experiment(name)
        report()
    elif args.cmd == "gate":
        payload = None
        if args.hook:
            raw = sys.stdin.read()
            payload = json.loads(raw) if raw.strip() else {}
        trusted = args.trusted.resolve() if args.trusted else committed_copy(RUNS / "trusted-head")
        return gate_command(args.hook, trusted, args.workspace.resolve(), payload, args.scope)
    elif args.cmd == "report":
        report()
    elif args.cmd == "lock":
        write_lock()
    return 0


if __name__ == "__main__":
    sys.exit(main())
