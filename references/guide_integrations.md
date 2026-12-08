# Tools & Integration Analysis

Inventory scripts, shell commands, MCP tools, APIs, model calls, CLIs, local services and platform-specific capabilities. For each integration record: identifier, type, source, callsite, trigger, input contract, output contract, side effects, permissions, config/secrets, timeout/retry/fallback, error semantics, cost and evidence.

Trace caller → adapter/tool → external target → response → consumer. Distinguish declared integrations, statically referenced integrations and runtime-observed calls. Check whether dependencies are optional/required, version-pinned, installable and compatible with the target Agent platform. Never expose secret values.
