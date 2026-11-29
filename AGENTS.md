# AGENTS.md

Short on purpose. Read the linked files when you need them.

1. Task specifications live in `specifications/`. Start with the one you were given.
2. Architecture rules live in `architecture/`. Read `harness/guides/architecture-context.md` first.
3. Build and test: `mvn -q test` (Java 17, Maven).
4. You are done only when `python3 harness/harness.py gate` passes. Its feedback tells you what to fix.
5. Never modify files listed in `harness/protected-paths.txt`. Propose exceptions in your final message instead.
