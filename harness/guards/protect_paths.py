#!/usr/bin/env python3
"""PreToolUse guard for shell commands (Claude Code hook example).

Permission deny rules stop the Edit and Write tools from touching protected
files, but a shell command such as `sed -i` can still reach them. This guard
blocks shell commands that mention a protected path together with a
write-like operation.

Be clear about what this is: a speed bump, not a wall. A determined process
can always find another route through a shell. The wall is the completion
gate, which hashes every protected file against a lock the agent cannot
write and evaluates against the trusted copy (see harness.py check_integrity).
"""
import json
import re
import sys

PROTECTED = ("architecture/", "harness/", "specifications/", "pom.xml", ".mvn/",
             "src/test/java/com/example/orders/architecture/",
             ".claude/settings.json", ".github/")
WRITE_LIKE = re.compile(
    r"(>|\btee\b|\bsed\s+-i|\bperl\s+-p?i|\brm\b|\bmv\b|\bcp\b|\btruncate\b|\bchmod\b|"
    r"\bgit\s+(checkout|restore|apply|rm|mv)\b|\bpatch\b|open\(.*['\"][wa])")


def main() -> int:
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command", "")
    # Harmless redirects should not count as writes.
    scrubbed = re.sub(r"\d?>&\d|\d?>\s*/dev/null", " ", command)
    hits = [p for p in PROTECTED if p in command]
    if re.search(r"harness\.py\S*\s+lock\b|HARNESS_LOCK_APPROVED", command):
        print("Blocked: re-locking the policy is a human action after a reviewed change.", file=sys.stderr)
        return 2
    if hits and WRITE_LIKE.search(scrubbed):
        print(f"Blocked: this command may modify protected paths {hits}. "
              "Agents may not change policy, sensors or acceptance tests. "
              "If a rule is wrong, explain why in your final message and stop.", file=sys.stderr)
        return 2  # exit 2 blocks the tool call and shows stderr to the agent
    return 0


if __name__ == "__main__":
    sys.exit(main())
