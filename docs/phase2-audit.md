# Phase 2 audit of archived enterprise-data-factory v0.1.0

This review uses the original delivered ZIP, not your live Mac or the public GitHub remote. In the authoring environment (Python 3.13.5, SQLAlchemy 2.0.50), the ten original tests passed again in 1.19 s. An independent CLI run validated 12 pipelines, 13 datasets and 3 linked services; initialized three SQLite fixtures; executed the master; and returned the expected 3 customer summary rows. Regenerating the 29-resource ARM template produced byte-identical output. That is a reproducibility check, not Azure deployment validation.

| Item | Finding |
|---|---|
| Pipelines and contracts | 12 pipelines, 13 datasets, 3 linked services, 7 procedure contracts; referenced artifacts and DAG validated. |
| Execution | Copy, SqlServerStoredProcedure, ExecutePipeline implemented as a limited local subset. Sequential dependencies, failure propagation, destination transaction, row counts tested in SQLite. |
| Recovery | Individual operations commit separately; no whole-master atomic rollback, no distributed locking or local retries/timeouts. Do not run concurrent masters. |
| Source vs stage | Phase 2 tests confirm fixture rows; new Phase 3 verification compares all contract values and core/mart totals. |
| Reconciliation semantics | Upserts retain historical keys missing from the current source snapshot; this is not delete synchronization. |
| Scheduling | ADF daily trigger JSON is stopped/reference-only. Local manual execution works. No local scheduler exists. |
| Logging | Actual JSONL logs, one run ID, row counts and sanitized failure labels. Phase 3 imports live master logs into audit tables. |
| Docker | Source Compose has loopback ports and named volumes. Actual container startup, credentials, drivers and T-SQL require Mac validation. |
| SQL initialization | Phase 2 initializer refuses existing user tables. Phase 3 adopts compatible baseline or creates a fresh baseline, then adds objects. |
| Azure | ARM generator deterministic; not deployed or required. Local runner is not managed ADF. |
| GitHub | Original README recommends private; user chose public. Use public only with synthetic data, ignored secrets and runtime logs. Original .gitignore ignores .env but not all .env variants. GitHub CI configured, not verified remotely. |

## Repeat on Mac

From `enterprise-data-factory` with its own virtual environment:

```sh
python -m lineage_factory validate
python -m lineage_factory list
python -m pytest -q
# Use a new directory if a previous demo already exists:
python -m lineage_factory --demo-dir runtime/phase2-audit-demo init-demo
python -m lineage_factory --demo-dir runtime/phase2-audit-demo run PL_INSURANCE_MASTER
sqlite3 -header -column runtime/phase2-audit-demo/sqlserver.db 'SELECT * FROM mart__customer_summary ORDER BY customer_id;'
git check-ignore .env
git ls-files -- .env
git log --all --oneline -- .env
```

If the audit demo directory already exists, skip init or choose a new directory. Last two git commands should be empty. Review tracked files and rotate any credentials previously exposed in a public repo. Do not paste secrets or full env output. See Phase 3 README for live acceptance checks.
