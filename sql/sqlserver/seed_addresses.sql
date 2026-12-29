-- Synthetic illustrative addresses; insert only for already loaded fixture customers.
-- Not an upstream source feed. Existing address rows are not overwritten.
INSERT INTO dbo.customer_addresses(address_id,customer_id,address_type,city,state_name,postal_code,country_code)
SELECT a.address_id,a.customer_id,'HOME',a.city,a.state_name,a.postal_code,'IN'
FROM (VALUES (1,1,N'Bengaluru',N'Karnataka',N'560001'),
             (2,2,N'Mysuru',N'Karnataka',N'570001'),
             (3,3,N'Pune',N'Maharashtra',N'411001')) a(address_id,customer_id,city,state_name,postal_code)
JOIN dbo.customers c ON c.customer_id=a.customer_id
WHERE NOT EXISTS (SELECT 1 FROM dbo.customer_addresses x WHERE x.customer_id=a.customer_id AND x.address_type='HOME')
AND NOT EXISTS (SELECT 1 FROM dbo.customer_addresses x WHERE x.address_id=a.address_id);
