# Runtime Evaluation (`10_runtime_eval.json`)

Do not execute arbitrary Skill content during static inspection. Runtime tests require a disposable sandbox, explicit opt-in, resource/time limits and least privilege. Identify target Agent platform/version and required tools first.

`verification_status` uses: `not_assessed`, `static_supported`, `runtime_verified`, `externally_supported` or `contradicted`. `runtime_verified` is only valid with a non-empty `environment` and at least one case whose `evidence_ids` include a `kind=runtime` record; the CLI rejects forged claims. Each case records `command`, `run_record`, `result` and optionally `exit_code`, duration, tokens, tool calls and side effects.

Test suitable cases: happy path, ambiguous input, missing prerequisite, boundary input, tool failure, permission denial, unavailable service, multi-turn revision, repeated execution and recovery. Capture environment, prompt/input, trace, tool arguments/results, filesystem diff, final output, errors, latency, token/cost and human interventions. Redact secrets.

A model-generated walkthrough is simulation, not runtime evidence. A script unit test is not an Agent end-to-end test. Report untested cases and explain why. Compare Baseline/Target only under materially equivalent conditions and repeat tests when stability claims matter.
