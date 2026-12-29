-- Disposable integration fixture. Run only in a fresh insurance_core database.

CREATE SCHEMA stg;
GO

CREATE SCHEMA mart;
GO

CREATE TABLE stg.customers (customer_id BIGINT NULL, full_name NVARCHAR(255) NULL, email NVARCHAR(255) NULL);
GO

CREATE TABLE dbo.customers (customer_id BIGINT NOT NULL PRIMARY KEY, full_name NVARCHAR(255) NOT NULL, email NVARCHAR(255) NOT NULL);
GO

CREATE TABLE stg.policies (policy_id BIGINT NULL, customer_id BIGINT NULL, policy_type NVARCHAR(255) NULL, premium_cents BIGINT NULL);
GO

CREATE TABLE dbo.policies (policy_id BIGINT NOT NULL PRIMARY KEY, customer_id BIGINT NOT NULL, policy_type NVARCHAR(255) NOT NULL, premium_cents BIGINT NOT NULL, FOREIGN KEY (customer_id) REFERENCES dbo.customers(customer_id));
GO

CREATE TABLE stg.claims (claim_id BIGINT NULL, policy_id BIGINT NULL, claim_amount_cents BIGINT NULL, claim_status NVARCHAR(255) NULL);
GO

CREATE TABLE dbo.claims (claim_id BIGINT NOT NULL PRIMARY KEY, policy_id BIGINT NOT NULL, claim_amount_cents BIGINT NOT NULL, claim_status NVARCHAR(255) NOT NULL, FOREIGN KEY (policy_id) REFERENCES dbo.policies(policy_id));
GO

CREATE TABLE stg.payments (payment_id BIGINT NULL, policy_id BIGINT NULL, payment_amount_cents BIGINT NULL);
GO

CREATE TABLE dbo.payments (payment_id BIGINT NOT NULL PRIMARY KEY, policy_id BIGINT NOT NULL, payment_amount_cents BIGINT NOT NULL, FOREIGN KEY (policy_id) REFERENCES dbo.policies(policy_id));
GO

CREATE TABLE mart.customer_summary (customer_id BIGINT PRIMARY KEY, policy_count BIGINT NOT NULL, claim_amount_cents BIGINT NOT NULL, payment_amount_cents BIGINT NOT NULL);
GO

CREATE OR ALTER PROCEDURE dbo.usp_merge_customers
AS
BEGIN
 SET NOCOUNT ON;
 SET XACT_ABORT ON;
 BEGIN TRY
  BEGIN TRANSACTION;
  UPDATE dbo.customers SET full_name = (SELECT s.full_name FROM stg.customers AS s WHERE s.customer_id = customers.customer_id), email = (SELECT s.email FROM stg.customers AS s WHERE s.customer_id = customers.customer_id) WHERE EXISTS (SELECT 1 FROM stg.customers AS s WHERE s.customer_id = customers.customer_id);
  INSERT INTO dbo.customers (customer_id, full_name, email) SELECT s.customer_id, s.full_name, s.email FROM stg.customers AS s WHERE NOT EXISTS (SELECT 1 FROM dbo.customers AS t WHERE t.customer_id=s.customer_id);
  COMMIT TRANSACTION;
 END TRY
 BEGIN CATCH
  IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
  THROW;
 END CATCH
END;
GO

CREATE OR ALTER PROCEDURE dbo.usp_merge_policies
AS
BEGIN
 SET NOCOUNT ON;
 SET XACT_ABORT ON;
 BEGIN TRY
  BEGIN TRANSACTION;
  UPDATE dbo.policies SET customer_id = (SELECT s.customer_id FROM stg.policies AS s WHERE s.policy_id = policies.policy_id), policy_type = (SELECT s.policy_type FROM stg.policies AS s WHERE s.policy_id = policies.policy_id), premium_cents = (SELECT s.premium_cents FROM stg.policies AS s WHERE s.policy_id = policies.policy_id) WHERE EXISTS (SELECT 1 FROM stg.policies AS s WHERE s.policy_id = policies.policy_id);
  INSERT INTO dbo.policies (policy_id, customer_id, policy_type, premium_cents) SELECT s.policy_id, s.customer_id, s.policy_type, s.premium_cents FROM stg.policies AS s WHERE NOT EXISTS (SELECT 1 FROM dbo.policies AS t WHERE t.policy_id=s.policy_id);
  COMMIT TRANSACTION;
 END TRY
 BEGIN CATCH
  IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
  THROW;
 END CATCH
END;
GO

CREATE OR ALTER PROCEDURE dbo.usp_merge_claims
AS
BEGIN
 SET NOCOUNT ON;
 SET XACT_ABORT ON;
 BEGIN TRY
  BEGIN TRANSACTION;
  UPDATE dbo.claims SET policy_id = (SELECT s.policy_id FROM stg.claims AS s WHERE s.claim_id = claims.claim_id), claim_amount_cents = (SELECT s.claim_amount_cents FROM stg.claims AS s WHERE s.claim_id = claims.claim_id), claim_status = (SELECT s.claim_status FROM stg.claims AS s WHERE s.claim_id = claims.claim_id) WHERE EXISTS (SELECT 1 FROM stg.claims AS s WHERE s.claim_id = claims.claim_id);
  INSERT INTO dbo.claims (claim_id, policy_id, claim_amount_cents, claim_status) SELECT s.claim_id, s.policy_id, s.claim_amount_cents, s.claim_status FROM stg.claims AS s WHERE NOT EXISTS (SELECT 1 FROM dbo.claims AS t WHERE t.claim_id=s.claim_id);
  COMMIT TRANSACTION;
 END TRY
 BEGIN CATCH
  IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
  THROW;
 END CATCH
END;
GO

CREATE OR ALTER PROCEDURE dbo.usp_merge_payments
AS
BEGIN
 SET NOCOUNT ON;
 SET XACT_ABORT ON;
 BEGIN TRY
  BEGIN TRANSACTION;
  UPDATE dbo.payments SET policy_id = (SELECT s.policy_id FROM stg.payments AS s WHERE s.payment_id = payments.payment_id), payment_amount_cents = (SELECT s.payment_amount_cents FROM stg.payments AS s WHERE s.payment_id = payments.payment_id) WHERE EXISTS (SELECT 1 FROM stg.payments AS s WHERE s.payment_id = payments.payment_id);
  INSERT INTO dbo.payments (payment_id, policy_id, payment_amount_cents) SELECT s.payment_id, s.policy_id, s.payment_amount_cents FROM stg.payments AS s WHERE NOT EXISTS (SELECT 1 FROM dbo.payments AS t WHERE t.payment_id=s.payment_id);
  COMMIT TRANSACTION;
 END TRY
 BEGIN CATCH
  IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
  THROW;
 END CATCH
END;
GO

CREATE OR ALTER PROCEDURE dbo.usp_validate_staging
AS
BEGIN
 SET NOCOUNT ON;
 SET XACT_ABORT ON;
 BEGIN TRY
  BEGIN TRANSACTION;
  IF (SELECT COUNT(*) FROM stg.customers WHERE customer_id IS NULL OR full_name IS NULL OR email IS NULL) > 0 THROW 51000, 'customers: NULL field', 1;
  IF (SELECT COUNT(*) FROM (SELECT customer_id FROM stg.customers GROUP BY customer_id HAVING COUNT(*) > 1) AS duplicates) > 0 THROW 51000, 'customers: duplicate key', 1;
  IF (SELECT COUNT(*) FROM stg.customers WHERE customer_id <= 0) > 0 THROW 51000, 'customers: nonpositive key', 1;
  IF (SELECT COUNT(*) FROM stg.policies WHERE policy_id IS NULL OR customer_id IS NULL OR policy_type IS NULL OR premium_cents IS NULL) > 0 THROW 51000, 'policies: NULL field', 1;
  IF (SELECT COUNT(*) FROM (SELECT policy_id FROM stg.policies GROUP BY policy_id HAVING COUNT(*) > 1) AS duplicates) > 0 THROW 51000, 'policies: duplicate key', 1;
  IF (SELECT COUNT(*) FROM stg.policies WHERE policy_id <= 0) > 0 THROW 51000, 'policies: nonpositive key', 1;
  IF (SELECT COUNT(*) FROM stg.policies WHERE premium_cents < 0) > 0 THROW 51000, 'policies: negative amount', 1;
  IF (SELECT COUNT(*) FROM stg.claims WHERE claim_id IS NULL OR policy_id IS NULL OR claim_amount_cents IS NULL OR claim_status IS NULL) > 0 THROW 51000, 'claims: NULL field', 1;
  IF (SELECT COUNT(*) FROM (SELECT claim_id FROM stg.claims GROUP BY claim_id HAVING COUNT(*) > 1) AS duplicates) > 0 THROW 51000, 'claims: duplicate key', 1;
  IF (SELECT COUNT(*) FROM stg.claims WHERE claim_id <= 0) > 0 THROW 51000, 'claims: nonpositive key', 1;
  IF (SELECT COUNT(*) FROM stg.claims WHERE claim_amount_cents < 0) > 0 THROW 51000, 'claims: negative amount', 1;
  IF (SELECT COUNT(*) FROM stg.payments WHERE payment_id IS NULL OR policy_id IS NULL OR payment_amount_cents IS NULL) > 0 THROW 51000, 'payments: NULL field', 1;
  IF (SELECT COUNT(*) FROM (SELECT payment_id FROM stg.payments GROUP BY payment_id HAVING COUNT(*) > 1) AS duplicates) > 0 THROW 51000, 'payments: duplicate key', 1;
  IF (SELECT COUNT(*) FROM stg.payments WHERE payment_id <= 0) > 0 THROW 51000, 'payments: nonpositive key', 1;
  IF (SELECT COUNT(*) FROM stg.payments WHERE payment_amount_cents < 0) > 0 THROW 51000, 'payments: negative amount', 1;
  IF (SELECT COUNT(*) FROM stg.policies AS c WHERE NOT EXISTS (SELECT 1 FROM stg.customers AS p WHERE p.customer_id=c.customer_id)) > 0 THROW 51000, 'policies: missing parent customers', 1;
  IF (SELECT COUNT(*) FROM stg.claims AS c WHERE NOT EXISTS (SELECT 1 FROM stg.policies AS p WHERE p.policy_id=c.policy_id)) > 0 THROW 51000, 'claims: missing parent policies', 1;
  IF (SELECT COUNT(*) FROM stg.payments AS c WHERE NOT EXISTS (SELECT 1 FROM stg.policies AS p WHERE p.policy_id=c.policy_id)) > 0 THROW 51000, 'payments: missing parent policies', 1;
  IF (SELECT COUNT(*) FROM stg.claims WHERE claim_status NOT IN ('APPROVED','PENDING','REJECTED')) > 0 THROW 51000, 'claims: invalid status', 1;
  COMMIT TRANSACTION;
 END TRY
 BEGIN CATCH
  IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
  THROW;
 END CATCH
END;
GO

CREATE OR ALTER PROCEDURE dbo.usp_reconcile
AS
BEGIN
 SET NOCOUNT ON;
 SET XACT_ABORT ON;
 BEGIN TRY
  BEGIN TRANSACTION;
  IF (SELECT COUNT(*) FROM stg.customers AS s WHERE NOT EXISTS (SELECT 1 FROM dbo.customers AS t WHERE t.customer_id=s.customer_id AND t.full_name=s.full_name AND t.email=s.email)) > 0 THROW 51000, 'customers: staged row missing or differs in core', 1;
  IF (SELECT COUNT(*) FROM stg.policies AS s WHERE NOT EXISTS (SELECT 1 FROM dbo.policies AS t WHERE t.policy_id=s.policy_id AND t.customer_id=s.customer_id AND t.policy_type=s.policy_type AND t.premium_cents=s.premium_cents)) > 0 THROW 51000, 'policies: staged row missing or differs in core', 1;
  IF (SELECT COUNT(*) FROM stg.claims AS s WHERE NOT EXISTS (SELECT 1 FROM dbo.claims AS t WHERE t.claim_id=s.claim_id AND t.policy_id=s.policy_id AND t.claim_amount_cents=s.claim_amount_cents AND t.claim_status=s.claim_status)) > 0 THROW 51000, 'claims: staged row missing or differs in core', 1;
  IF (SELECT COUNT(*) FROM stg.payments AS s WHERE NOT EXISTS (SELECT 1 FROM dbo.payments AS t WHERE t.payment_id=s.payment_id AND t.policy_id=s.policy_id AND t.payment_amount_cents=s.payment_amount_cents)) > 0 THROW 51000, 'payments: staged row missing or differs in core', 1;
  COMMIT TRANSACTION;
 END TRY
 BEGIN CATCH
  IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
  THROW;
 END CATCH
END;
GO

CREATE OR ALTER PROCEDURE dbo.usp_publish_customer_summary
AS
BEGIN
 SET NOCOUNT ON;
 SET XACT_ABORT ON;
 BEGIN TRY
  BEGIN TRANSACTION;
  DELETE FROM mart.customer_summary;
  INSERT INTO mart.customer_summary (customer_id, policy_count, claim_amount_cents, payment_amount_cents)
SELECT c.customer_id,
 (SELECT COUNT(*) FROM dbo.policies p WHERE p.customer_id=c.customer_id),
 COALESCE((SELECT SUM(cl.claim_amount_cents) FROM dbo.claims cl JOIN dbo.policies p ON p.policy_id=cl.policy_id WHERE p.customer_id=c.customer_id),0),
 COALESCE((SELECT SUM(pm.payment_amount_cents) FROM dbo.payments pm JOIN dbo.policies p ON p.policy_id=pm.policy_id WHERE p.customer_id=c.customer_id),0)
FROM dbo.customers c;
  COMMIT TRANSACTION;
 END TRY
 BEGIN CATCH
  IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
  THROW;
 END CATCH
END;
GO
