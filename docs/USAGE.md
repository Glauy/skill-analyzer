# Usage

Python 3.10+; standard library only.

```bash
python scripts/cli.py init ./path-to-skill --level standard
python scripts/cli.py status <project_id>
python scripts/cli.py inventory <project_id>
python scripts/cli.py report <project_id>
python scripts/cli.py viewer --workspace <workspace>
```

`init` copies source into original/snapshot and performs static pre-scan. `inventory` creates deterministic project structure and reference inventory. Semantic artifacts are produced by the Agent according to `SKILL.md` and the guides, then submitted through `commit`. Do not run untrusted scripts during static analysis.

For real execution, use a separately provisioned disposable sandbox with no production secrets. The CLI does not claim to provide an execution sandbox.
