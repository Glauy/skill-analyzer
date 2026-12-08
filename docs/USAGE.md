# Usage

Python 3.10+; standard library only.

```bash
python scripts/cli.py init ./path-to-skill --level standard
python scripts/cli.py status <project_id>
python scripts/cli.py inventory <project_id>
python scripts/cli.py report <project_id>
python scripts/cli.py viewer --workspace <workspace>
```

`init` copies source into original/snapshot, excludes VCS/dependency directories, and performs static pre-scan. `inventory` creates deterministic project structure and reference inventory. Semantic artifacts are produced by the Agent according to `SKILL.md` and `references/`, then submitted through `commit`.

## Required stages

| Level | Required artifacts |
|---|---|
| quick | evidence, mechanism, review |
| standard | quick + architecture, data_model, integrations, examples_eval |
| deep | standard + runtime_eval, ecosystem |

`commit` enforces stage dependencies and evidence references. `report` refuses to generate a final report while required stages are missing; record `skip --reason` for stages that cannot be executed, or use `report --draft` for a clearly marked draft.

## Runtime safety

Do not run untrusted scripts during static analysis. For real execution, use a separately provisioned disposable sandbox with no production secrets and explicit opt-in. `runtime_verified` requires `kind=runtime` evidence and a run record; simulation must be marked `simulated`.

The CLI does not claim to provide an execution sandbox.
