CREATE OR REPLACE VIEW v_customer_directory AS
SELECT customer_id, full_name, email FROM customer_source;
CREATE OR REPLACE VIEW v_payment_by_policy AS
SELECT policy_id, COUNT(*) AS payment_count, SUM(payment_amount_cents) AS payment_amount_cents
FROM payment_source GROUP BY policy_id;
