-- Additive migration. Phase 2 staging/core columns and seven procedure contracts stay unchanged.
CREATE SCHEMA audit;
GO
CREATE TABLE dbo.customer_addresses (
    address_id BIGINT NOT NULL PRIMARY KEY,
    customer_id BIGINT NOT NULL REFERENCES dbo.customers(customer_id),
    address_type NVARCHAR(20) NOT NULL CHECK (address_type IN ('HOME','WORK')),
    city NVARCHAR(100) NOT NULL,
    state_name NVARCHAR(100) NOT NULL,
    postal_code NVARCHAR(20) NOT NULL,
    country_code CHAR(2) NOT NULL,
    CONSTRAINT uq_customer_address_type UNIQUE (customer_id,address_type)
);
GO
CREATE TABLE dbo.policy_holders (
    policy_id BIGINT NOT NULL PRIMARY KEY REFERENCES dbo.policies(policy_id),
    customer_id BIGINT NOT NULL REFERENCES dbo.customers(customer_id),
    holder_role NVARCHAR(20) NOT NULL CHECK (holder_role='PRIMARY')
);
GO
CREATE TABLE dbo.transactions (
    transaction_id BIGINT NOT NULL PRIMARY KEY,
    payment_id BIGINT NOT NULL UNIQUE REFERENCES dbo.payments(payment_id),
    transaction_type NVARCHAR(20) NOT NULL CHECK (transaction_type='PAYMENT'),
    amount_cents BIGINT NOT NULL CHECK (amount_cents>=0)
);
GO
CREATE TABLE audit.pipeline_runs (
    run_id CHAR(36) NOT NULL PRIMARY KEY,
    pipeline_name NVARCHAR(128) NOT NULL,
    status NVARCHAR(16) NOT NULL CHECK (status IN ('SUCCEEDED','FAILED','INCOMPLETE')),
    started_at DATETIME2(6) NOT NULL,
    ended_at DATETIME2(6) NOT NULL,
    log_sha256 CHAR(64) NOT NULL,
    event_count INT NOT NULL CHECK (event_count>0),
    CONSTRAINT ck_run_time CHECK (ended_at>=started_at)
);
GO
CREATE TABLE audit.pipeline_events (
    run_id CHAR(36) NOT NULL REFERENCES audit.pipeline_runs(run_id),
    event_no INT NOT NULL CHECK (event_no>0),
    event_at DATETIME2(6) NOT NULL,
    event_type NVARCHAR(32) NOT NULL,
    pipeline_name NVARCHAR(128) NOT NULL,
    activity_name NVARCHAR(128) NULL,
    rows_copied BIGINT NULL CHECK (rows_copied>=0),
    CONSTRAINT pk_pipeline_events PRIMARY KEY (run_id,event_no)
);
GO
ALTER TABLE dbo.customers ADD CONSTRAINT ck_customer_positive CHECK (customer_id>0);
GO
ALTER TABLE dbo.policies ADD CONSTRAINT ck_policy_valid CHECK (policy_id>0 AND premium_cents>=0);
GO
ALTER TABLE dbo.claims ADD CONSTRAINT ck_claim_valid CHECK (claim_id>0 AND claim_amount_cents>=0 AND claim_status IN ('APPROVED','PENDING','REJECTED'));
GO
ALTER TABLE dbo.payments ADD CONSTRAINT ck_payment_valid CHECK (payment_id>0 AND payment_amount_cents>=0);
GO
CREATE INDEX ix_policies_customer ON dbo.policies(customer_id);
GO
CREATE INDEX ix_claims_policy ON dbo.claims(policy_id);
GO
CREATE INDEX ix_payments_policy ON dbo.payments(policy_id);
GO
CREATE INDEX ix_policy_holders_customer ON dbo.policy_holders(customer_id);
GO
CREATE INDEX ix_pipeline_runs_started ON audit.pipeline_runs(started_at);
GO
CREATE INDEX ix_pipeline_events_pipeline ON audit.pipeline_events(pipeline_name,event_at);
GO
CREATE OR ALTER VIEW mart.v_customer_portfolio AS
SELECT c.customer_id,c.full_name,c.email,a.city,s.policy_count,s.claim_amount_cents,s.payment_amount_cents
FROM dbo.customers c
LEFT JOIN dbo.customer_addresses a ON a.customer_id=c.customer_id AND a.address_type='HOME'
LEFT JOIN mart.customer_summary s ON s.customer_id=c.customer_id;
GO
CREATE OR ALTER VIEW mart.v_policy_financials AS
SELECT p.policy_id,p.customer_id,p.policy_type,p.premium_cents,
    COALESCE(cl.claim_amount_cents,0) AS claim_amount_cents,
    COALESCE(pm.payment_amount_cents,0) AS payment_amount_cents
FROM dbo.policies p
LEFT JOIN (SELECT policy_id,SUM(claim_amount_cents) AS claim_amount_cents FROM dbo.claims GROUP BY policy_id) cl ON cl.policy_id=p.policy_id
LEFT JOIN (SELECT policy_id,SUM(payment_amount_cents) AS payment_amount_cents FROM dbo.payments GROUP BY policy_id) pm ON pm.policy_id=p.policy_id;
GO
CREATE OR ALTER VIEW audit.v_pipeline_run_summary AS
SELECT r.run_id,r.pipeline_name,r.status,r.started_at,r.ended_at,r.event_count,
    COALESCE(SUM(e.rows_copied),0) AS rows_copied
FROM audit.pipeline_runs r LEFT JOIN audit.pipeline_events e ON r.run_id=e.run_id
GROUP BY r.run_id,r.pipeline_name,r.status,r.started_at,r.ended_at,r.event_count;
GO
CREATE OR ALTER PROCEDURE dbo.usp_refresh_insurance_extensions
AS
BEGIN
 SET NOCOUNT ON;
 SET XACT_ABORT ON;
 BEGIN TRY
  BEGIN TRANSACTION;
  UPDATE h SET customer_id=p.customer_id FROM dbo.policy_holders h JOIN dbo.policies p ON p.policy_id=h.policy_id;
  INSERT INTO dbo.policy_holders(policy_id,customer_id,holder_role)
  SELECT p.policy_id,p.customer_id,'PRIMARY' FROM dbo.policies p
  WHERE NOT EXISTS (SELECT 1 FROM dbo.policy_holders h WHERE h.policy_id=p.policy_id);
  UPDATE t SET amount_cents=p.payment_amount_cents FROM dbo.transactions t JOIN dbo.payments p ON p.payment_id=t.payment_id;
  INSERT INTO dbo.transactions(transaction_id,payment_id,transaction_type,amount_cents)
  SELECT p.payment_id,p.payment_id,'PAYMENT',p.payment_amount_cents FROM dbo.payments p
  WHERE NOT EXISTS (SELECT 1 FROM dbo.transactions t WHERE t.payment_id=p.payment_id);
  COMMIT TRANSACTION;
 END TRY
 BEGIN CATCH
  IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
  THROW;
 END CATCH
END;
GO
