# Database model and lineage contract

The physical Phase 2 contract remains unchanged. `contracts/phase2-tables.json` and `phase2-procedures.json` are exact copies of the supplied Phase 2 artifacts. Stable identifiers use `table:<engine>:<database>:<schema>:<name>` and `procedure:<engine>:<database>:<schema>:<name>`. The `sqlserver` namespace is retained for T-SQL assets even though the actual local engine is Azure SQL Database. Inventory distinguishes actual runtime catalog evidence from planned metadata.

## Ownership

- MySQL `insurance_source`: `customer_source`, `payment_source` and two source views. Payment policy IDs refer logically to the partner system; there is no cross-engine physical foreign key.
- PostgreSQL `insurance_partner.public`: `policy_source`, `claim_source` and two source views. Customer IDs refer logically to the MySQL customer feed. Existing source schema preserved; staging validates cross-source references.
- Local Azure SQL `insurance_core.stg`: nullable snapshot tables for customers, policies, claims, payments. Duplicates/nulls are permitted in staging so validation can detect them.
- `dbo`: four existing core tables plus customer_addresses, policy_holders, transactions and schema_migrations. Existing core FKs, new CHECK constraints, and query indexes.
- `mart`: customer_summary, v_customer_portfolio, v_policy_financials. Claims and payments are aggregated separately to avoid fanout multiplication.
- `audit`: pipeline_runs, pipeline_events, v_pipeline_run_summary. JSONL events come from the real local Phase 2 executor, not an invented event generator.

## Additional entities

| Table | Primary key | References | Purpose |
|---|---|---|---|
| dbo.customer_addresses | address_id | customer_id -> dbo.customers | Synthetic HOME/WORK addresses; unique customer/address type |
| dbo.policy_holders | policy_id | policies, customers | Single primary holder per policy; current policy relationship |
| dbo.transactions | transaction_id | unique payment_id -> payments | One payment transaction per payment, refreshed amount |
| audit.pipeline_runs | run_id | none | master status, timestamps, log hash, event count |
| audit.pipeline_events | run_id,event_no | pipeline_runs | ordered activity/pipeline events and copied row counts |
| dbo.schema_migrations | version_id | none | baseline/adoption and SHA-256 checksums of SQL migration files |

Existing `dbo.policies.customer_id` references customers; claims/payments reference policies. The new eighth procedure `dbo.usp_refresh_insurance_extensions` reads policies and payments to upsert holders and transactions. `seed_addresses.sql` is a separate opt-in demo reference-data script (no fabricated upstream source feed). It only adds addresses for existing fixture customer IDs. Do not use this seed for real customer records.

## Execution and limitations

Phase 2 still owns staging refresh, validation, 4 core upserts, reconciliation and customer mart publish. Phase 3 adds the eighth procedure after a successful master and records real audit evidence. If master fails, no enrichment occurs; its audit can still be stored. An interruption after the master may require `refresh` or `import-log`. Audit success refers to the Phase 2 master, not later enrichment. Existing core keys are retained if absent in source. There is no delete propagation, CDC, multi-currency accounting, multiple holder roles or distributed transaction. Amounts are integer cents in one synthetic currency. No real insurance/PII data.

The verification command compares each source and staging row, then checks staged keys and values in core and calculates the mart totals independently. Additional core historical keys are reported, not treated as an error. Run only with no concurrent writers; this is not a distributed consistent snapshot. Metadata export reads live schemas, columns, keys, foreign keys, view/procedure names, not business rows, connection strings or code bodies. Later static parsing will add source-file/line evidence.
