# Tools & Integration Analysis

Inventory scripts, shell commands, MCP tools, APIs, model calls, CLIs, local services and platform-specific capabilities. For each integration record: identifier, type, source, callsite, trigger, input contract, output contract, side effects, permissions, config/secrets, timeout/retry/fallback, error semantics, cost and evidence.

Trace caller → adapter/tool → external target → response → consumer. Distinguish declared integrations, statically referenced integrations and runtime-observed calls. Check whether dependencies are optional/required, version-pinned, installable and compatible with the target Agent platform. Never expose secret values.

Each integration in `09_integrations.json` requires `id`, `name`, `type`, `purpose`, `entrypoint`, `side_effects` and at least one `evidence_ids` reference. Record inputs, outputs, permissions, config/secrets, timeout/retry, cost and error handling when observable; mark unknown fields instead of guessing.
