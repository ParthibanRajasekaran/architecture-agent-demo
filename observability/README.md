# Observability

Every harness run appends OTel-inspired span records (JSON lines, not exported through an OpenTelemetry SDK) to `observability/runs/<run-id>.jsonl`
(git-ignored). `python3 harness/harness.py report` turns them into the metrics table used in the talk.

| Span | Key attributes |
|---|---|
| `invoke_agent scripted-replay` (root) | `gen_ai.operation.name=invoke_agent`, `gen_ai.agent.name`, `harness.task.outcome`, `harness.attempts`, `harness.policy.interventions`, `harness.human.interventions` (token attributes only when a model is called) |
| `execute_tool apply_change` | `gen_ai.operation.name=execute_tool`, `gen_ai.tool.name`, `harness.attempt` |
| `harness.evaluate` | `harness.check.build`, `.unit`, `.acceptance`, `.architecture`, `.integrity`, `harness.violation.count` |
| `harness.feedback` | `harness.feedback.items`, `harness.feedback.file` |

`gen_ai.*` names follow the OpenTelemetry GenAI semantic conventions, which are still
evolving (https://github.com/open-telemetry/semantic-conventions-genai) and may change.
`harness.*` names are this demo's own. The demo writes JSON lines rather than exporting through an
OTel SDK so it has no dependencies; swapping the `Trace` class in `harness/harness.py` for an OTLP
exporter is the production step.

All other spans are children of the `invoke_agent` root span. Token attributes are omitted because the
experiments are scripted replays and no model is called.

The CI gate scope is described under "Trusted evaluation".
