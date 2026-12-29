CREATE TABLE public.policy_source (policy_id BIGINT NOT NULL PRIMARY KEY, customer_id BIGINT NOT NULL, policy_type VARCHAR(255) NOT NULL, premium_cents BIGINT NOT NULL);

INSERT INTO public.policy_source (policy_id, customer_id, policy_type, premium_cents) VALUES
(101, 1, 'HEALTH', 120000),
(102, 2, 'MOTOR', 80000),
(103, 1, 'LIFE', 200000);

CREATE TABLE public.claim_source (claim_id BIGINT NOT NULL PRIMARY KEY, policy_id BIGINT NOT NULL, claim_amount_cents BIGINT NOT NULL, claim_status VARCHAR(255) NOT NULL);

INSERT INTO public.claim_source (claim_id, policy_id, claim_amount_cents, claim_status) VALUES
(1001, 101, 25000, 'APPROVED'),
(1002, 102, 15000, 'PENDING');
