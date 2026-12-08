# Runtime Evaluation

Do not execute arbitrary Skill content during static inspection. Runtime tests require a disposable sandbox, explicit opt-in, resource/time limits and least privilege. Identify target Agent platform/version and required tools first.

Test suitable cases: happy path, ambiguous input, missing prerequisite, boundary input, tool failure, permission denial, unavailable service, multi-turn revision, repeated execution and recovery. Capture environment, prompt/input, trace, tool arguments/results, filesystem diff, final output, errors, latency, token/cost and human interventions. Redact secrets.

A model-generated walkthrough is simulation, not runtime evidence. A script unit test is not an Agent end-to-end test. Report untested cases and explain why. Compare Baseline/Target only under materially equivalent conditions and repeat tests when stability claims matter.
