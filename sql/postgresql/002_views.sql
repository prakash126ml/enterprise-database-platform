CREATE OR REPLACE VIEW public.v_policy_directory AS
SELECT policy_id, customer_id, policy_type, premium_cents FROM public.policy_source;
CREATE OR REPLACE VIEW public.v_claim_by_policy AS
SELECT policy_id, COUNT(*) AS claim_count, SUM(claim_amount_cents) AS claim_amount_cents
FROM public.claim_source GROUP BY policy_id;
