# Evidence & Findings

先提交 `evidence` 产物，再提交引用它的机制、架构、数据模型、审查、实测与集成产物。`commit` 会检查每个 `evidence_ids` 是否存在于已提交的 `08_evidence.json`，悬空引用直接拒绝。

Every material claim must point to one or more evidence records. Source evidence uses relative path and line range; runtime evidence uses run/case/event IDs; external evidence uses URL, publisher and retrieval time. Store the minimum excerpt needed.

`evidence_id` 一旦提交应保持稳定；修正旧证据时用新的 evidence ID 或明确 supersedes 关系，不要静默改写历史。

Classify claims as fact, inference, hypothesis or recommendation. Track verification status separately: not_assessed, static_supported, runtime_verified, externally_supported or contradicted. Report severity uses P0-P3 (P0=critical, P1=high, P2=medium, P3=low/info) and must describe impact, not confidence.

If evidence conflicts, preserve both records and explain the discrepancy. Missing evidence is an explicit gap, not permission to guess.
