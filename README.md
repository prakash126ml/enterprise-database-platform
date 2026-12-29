# enterprise-database-platform v0.1.0 — Phase 3

Local-only insurance database platform for Apple M2 Pro / ARM64, 16 GB RAM, Python 3.13. No Azure subscription, cloud application deployment, or OpenAI key needed at this stage. Phase 2 remains the actual pipeline runner. This repository reuses the same three database services and the original table/procedure contracts; it does not create duplicate containers by default.

## Project layout

- `sql/mysql/`, `sql/postgresql/`: Phase 2 baseline seed scripts and additive source reporting views.
- `sql/sqlserver/`: exact Phase 2 baseline (9 tables, 7 procedures), versioned enterprise extension (5 tables, 1 procedure, 3 views, 6 named indexes, 4 added core checks), migration-history table, optional synthetic address seeds.
- `contracts/`: original v1 table and procedure contracts copied unchanged.
- `src/insurance_db/`: connection preflight, migrations, pipeline integration, audit import, row reconciliation and live metadata inventory.
- `docs/phase2-audit.md`, `docs/data-model.md`, `docs/test-results.txt`: audit, explanation and validation evidence.
- `compose.yaml`: OPTIONAL fresh standalone stack only. Existing Phase 2 users do not run it.
- `tests/` and `.github/workflows/`: local automated tests and public-safe CI.

## 1. Existing Phase 2 user (recommended)

Keep the five repositories as siblings under `~/Developer/enterprise-data-lineage`. Verify Phase 2 first using `docs/phase2-audit.md`. Keep credentials only in `enterprise-data-factory/.env` (ignored and chmod 600). Do not copy them to source code. The CLI automatically reads the sibling `.env`, but does not echo URLs. Credentials must be valid and the SQL URL must use `insurance_core`, ODBC Driver 18, and a loopback host; local self-signed certificate trust is allowed. For URL-special characters, URL-encode the password. `MYSQL_PASSWORD` and `POSTGRES_PASSWORD` must match the passwords used when source containers were initially created.

Start existing services (not the new Compose file):

```sh
cd ~/Developer/enterprise-data-lineage/enterprise-data-factory
docker compose --profile sources up -d
docker start lineage-sqldb
docker ps
```

If SQL container is missing/exited, check `docker ps -a`, `docker logs --tail 80 lineage-sqldb`. Password policy: >=8 characters with at least 3 character classes. Do not delete or recreate containers that hold data. Use Microsoft container quickstart to configure a new disposable server only if necessary: https://learn.microsoft.com/en-us/azure/azure-sql/database/azure-sql-database-container-quickstart. The original SQL container may not have a named volume; preserve it. Do not stop SQL during migrations. Stop Neo4j/Ollama during initial database-heavy testing.

## 2. Install this repository

```sh
cd ~/Developer/enterprise-data-lineage/enterprise-database-platform
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[live,test]'
python -m pytest -q
```

Phase 2 must also have its own `.venv` with `python -m pip install -e '.[live,test]'` installed. This repository executes that interpreter explicitly; no shared Python environment is required.

## 3. Verify/create the database and migrate

```sh
python -m insurance_db preflight
```

This command only checks connectivity and reports contract readiness separately. If SQL fails because `insurance_core` is missing, but your SQL server and credentials are correct, execute `python -m insurance_db create-core`, then retry preflight. `create-core` connects to `master` in autocommit mode and checks `sys.databases` before creating the application database; it does not drop existing databases. All URLs must still point at their intended application database. If authentication fails, correct the existing credentials rather than deleting data.

After all three connections work, stop concurrent writers (no other pipeline run, migrations, manual changes). Take a backup of any data you need. These are disposable synthetic databases; never use this migration for production.

```sh
python -m insurance_db migrate
```

The SQL migration adopts a complete compatible Phase 2 schema, checks the seven procedure definitions against the baseline and applies additive migration 002 in a transaction. If empty, it installs baseline 001 instead. Partial or incompatible baseline objects stop the process; no automatic destructive repair. The source databases adopt the existing two tables per engine, or create and seed both if empty. Source views use CREATE OR REPLACE. MySQL DDL may implicitly commit, so cross-engine migration is not atomic; if a source migration partially fails, inspect and repair that engine before retrying. SQL records version/checksum and whether baseline was adopted or applied. A second migrate should report already applied/adopted and recreate compatible source views. Do not edit applied migrations. The baseline adoption checksum identifies the canonical file, not a proof every aspect of pre-existing DDL is byte-identical.

If `migrate` fails, stop and review the printed batch number, schema and logs securely. It does not emit raw connection strings or driver exception values. Do not run the old Phase 2 `init_sql_fixture.py` on an already migrated database.

## 4. Run the real cross-database workflow

```sh
python -m insurance_db run --seed-demo-addresses --expect-fixture
```

This command invokes Phase 2 `PL_INSURANCE_MASTER --mode live` via the sibling `.venv`, imports its one newly generated JSONL log, runs the eighth procedure and optionally seeds three synthetic addresses. It verifies source vs staging (full row values), staging vs core (all staged keys/values), independent customer totals, holders, payment transactions, source and core views, and audit event counts. The `--expect-fixture` option asserts the original synthetic results. If you intentionally changed the dataset, omit `--expect-fixture`; omit `--seed-demo-addresses` if not using original demo identities. A normal successful run ends with `LIVE RECONCILIATION PASSED`.

```sh
python -m insurance_db verify --expect-fixture
python -m insurance_db inventory
```

Inventory writes ignored `runtime/schema-inventory.json` (live catalog metadata only, no actual business records). Run `python -m insurance_db run --seed-demo-addresses --expect-fixture` a second time to validate repeatability. A distinct actual run gets a new audit record; no duplicate business keys. If you executed the Phase 2 live runner directly instead, run `python -m insurance_db refresh --seed-demo-addresses` after a successful master, then `verify`. To import an old live master log use `python -m insurance_db import-log /path/to/master-run.jsonl` (same file imported twice is idempotent; demo logs rejected). Never import a log while it is still being written.

Expected original fixture results:

| customer_id | policy_count | claim_amount_cents | payment_amount_cents |
|---|---:|---:|---:|
|1|2|25000|320000|
|2|1|15000|80000|
|3|0|0|0|

Expected 3 customers, 3 policies, 2 claims, 3 payments, 3 addresses, 3 policy holders and 3 payment transactions. 11 copied source rows across 4 feeds. 12 successful pipelines including master. Audit rows vary with run history.

## 5. DBeaver demonstration (SQL connection to insurance_core)

```sql
SELECT * FROM mart.customer_summary ORDER BY customer_id;
SELECT * FROM mart.v_customer_portfolio ORDER BY customer_id;
SELECT * FROM mart.v_policy_financials ORDER BY policy_id;
SELECT * FROM dbo.policy_holders ORDER BY policy_id;
SELECT * FROM dbo.transactions ORDER BY transaction_id;
SELECT * FROM audit.v_pipeline_run_summary ORDER BY started_at DESC;
SELECT * FROM dbo.schema_migrations ORDER BY version_id;
```

MySQL: `SELECT * FROM v_payment_by_policy ORDER BY policy_id;` PostgreSQL: `SELECT * FROM public.v_claim_by_policy ORDER BY policy_id;`. These queries use separate DBeaver connections.

## 6. Optional fresh standalone stack (not for the existing Mac setup)

Use only if all three ports are free and you intend to create a separate disposable environment. Do not run alongside the Phase 2 containers. Copy `.env.example` to `.env`, `chmod 600 .env`, set strong passwords and matching URLs, review Microsoft license. `docker compose --env-file .env up -d` creates persistent volumes, including `/var/opt/mssql` for the preview. Confirm readiness and run `python -m insurance_db --env-file .env create-core`, then `preflight`, `migrate`, `run` with the same `--env-file .env` before each subcommand. The sibling Phase 2 source/venv is still required. No cloud resource needed. Never use `down -v` unless you deliberately want to destroy these separate synthetic volumes.

## 7. Public GitHub

```sh
git init -b main
git check-ignore .env
git add .
git status
git diff --cached --stat
git ls-files -- .env
git commit -m 'Implement local insurance database platform and live reconciliation'
gh repo create enterprise-database-platform --public --source=. --remote=origin --push
```

If remote already exists, inspect `git remote -v` and use that existing remote instead of creating another. Review all staged content and check for credentials before committing. `.env` and runtime inventory/logs are ignored. Use only synthetic data. Rotate credentials if ever exposed. CI only runs offline tests; no secrets or cloud infrastructure needed.

## Validation boundary

The authoring environment has no Docker/real database services. Offline tests exercise contract checks, SQL batch parsing, reconciliation, configuration safeguards and audit import (SQLite for test persistence). Live DDL/procedures, Docker startup, connector compatibility and execution are unverified until you run these steps on your Mac. This is the local Azure SQL Database preview engine, not full SQL Server Developer Edition or managed Azure Data Factory. No cloud validation is required for the agreed assignment demo. Do not claim that the two are equivalent.
