-- Deterministic (seeded) OLTP dataset for the business workload.
\set ON_ERROR_STOP on
SELECT setseed(0.20270420);

-- categories
INSERT INTO oltp.categories
SELECT i, 'category_' || i FROM generate_series(1, 50) i;

-- users : 500k
INSERT INTO oltp.users
SELECT i,
       'user_' || i,
       'user' || i || '@example.com',
       (ARRAY['east','west','north','south','central'])[1 + (i % 5)],
       (i % 4)::smallint,
       (random() * 100000)::numeric(12,2),
       TIMESTAMP '2021-01-01' + (random() * 1500) * INTERVAL '1 day'
FROM generate_series(1, 500000) i;

-- customers : 200k
INSERT INTO oltp.customers
SELECT i,
       'customer_' || i,
       (ARRAY['BUILDING','AUTOMOBILE','FURNITURE','MACHINERY','HOUSEHOLD'])[1 + (i % 5)],
       (ARRAY['CHINA','INDIA','JAPAN','KOREA','VIETNAM','THAILAND','INDONESIA','BRAZIL'])[1 + (i % 8)],
       (random() * 90000)::numeric(12,2),
       TIMESTAMP '2021-01-01' + (random() * 1500) * INTERVAL '1 day'
FROM generate_series(1, 200000) i;

-- products : 50k
INSERT INTO oltp.products
SELECT i,
       'product_' || i,
       1 + (i % 50),
       (10 + random() * 1990)::numeric(10,2),
       (random() * 5000)::int,
       TIMESTAMP '2023-01-01' + (random() * 800) * INTERVAL '1 day'
FROM generate_series(1, 50000) i;

-- orders : 2M
INSERT INTO oltp.orders
SELECT i,
       1 + (i % 500000),
       1 + (i % 200000),
       (i % 5)::smallint,
       (20 + random() * 4980)::numeric(12,2),
       TIMESTAMP '2023-01-01' + (random() * 900) * INTERVAL '1 day'
FROM generate_series(1, 2000000) i;

-- order_items : 6M  (3 items per order on average)
INSERT INTO oltp.order_items
SELECT i,
       1 + (i % 2000000),
       1 + ((i::bigint * 7919) % 50000),
       1 + (i % 9),
       (5 + random() * 995)::numeric(10,2)
FROM generate_series(1, 6000000) i;

-- transactions : 1M
INSERT INTO oltp.transactions
SELECT i,
       1 + (i % 2000000),
       1 + (i % 500000),
       (10 + random() * 2990)::numeric(12,2),
       (i % 3)::smallint,
       TIMESTAMP '2023-01-01' + (random() * 900) * INTERVAL '1 day'
FROM generate_series(1, 1000000) i;

-- logs : 3M
INSERT INTO oltp.logs
SELECT i,
       1 + (i % 500000),
       (i % 4)::smallint,
       'event message payload ' || i,
       TIMESTAMP '2024-01-01' + (random() * 600) * INTERVAL '1 day'
FROM generate_series(1, 3000000) i;

\echo 'OLTP_DATA_LOADED'
