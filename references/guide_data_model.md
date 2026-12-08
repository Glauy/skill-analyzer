# Data Model & Lifecycle Analysis

1. Extract nouns, persisted files, JSON keys, state variables, API payloads and generated artifacts as candidate entities.
2. For each entity capture purpose, fields/types/constraints, origin, owner, storage, sensitivity and evidence.
3. Infer relationships only when supported by identifiers, references or explicit workflow semantics. Mark uncertain relations.
4. Trace each workflow node and record CRUD operations, actor, field-level changes, persistence and downstream consumer.
5. Model state transitions with source state, event/guard, target state, side effects and invalid transitions.
6. Inspect overwrite, append, delete, idempotency, partial writes, concurrency, recovery and retention.
7. Separate statically inferred operations from runtime-observed operations.

Required outputs: entity list, relation list, CRUD matrix, lifecycle narrative, state transition table, unresolved questions. Never invent a database schema when the Skill only manipulates loose files.
