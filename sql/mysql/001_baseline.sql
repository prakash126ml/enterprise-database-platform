CREATE TABLE customer_source (customer_id BIGINT NOT NULL PRIMARY KEY, full_name VARCHAR(255) NOT NULL, email VARCHAR(255) NOT NULL);

INSERT INTO customer_source (customer_id, full_name, email) VALUES
(1, 'Asha Rao', 'asha@example.invalid'),
(2, 'Ravi Kumar', 'ravi@example.invalid'),
(3, 'Meera Shah', 'meera@example.invalid');

CREATE TABLE payment_source (payment_id BIGINT NOT NULL PRIMARY KEY, policy_id BIGINT NOT NULL, payment_amount_cents BIGINT NOT NULL);

INSERT INTO payment_source (payment_id, policy_id, payment_amount_cents) VALUES
(5001, 101, 120000),
(5002, 102, 80000),
(5003, 103, 200000);
