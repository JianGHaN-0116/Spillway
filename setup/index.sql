-- Indexes + planner statistics.
-- Deliberately only a *realistic subset* of indexes is created so that
-- analytical queries still perform large scans (which is what produces the
-- wide query-cost distribution the study relies on).
\set ON_ERROR_STOP on

-- ---- TPC-H ----
ALTER TABLE tpch.region   ADD PRIMARY KEY (r_regionkey);
ALTER TABLE tpch.nation   ADD PRIMARY KEY (n_nationkey);
ALTER TABLE tpch.part     ADD PRIMARY KEY (p_partkey);
ALTER TABLE tpch.supplier ADD PRIMARY KEY (s_suppkey);
ALTER TABLE tpch.partsupp ADD PRIMARY KEY (ps_partkey, ps_suppkey);
ALTER TABLE tpch.customer ADD PRIMARY KEY (c_custkey);
ALTER TABLE tpch.orders   ADD PRIMARY KEY (o_orderkey);
ALTER TABLE tpch.lineitem ADD PRIMARY KEY (l_orderkey, l_linenumber);
CREATE INDEX li_shipdate_idx  ON tpch.lineitem (l_shipdate);
CREATE INDEX li_partkey_idx   ON tpch.lineitem (l_partkey);
CREATE INDEX li_suppkey_idx   ON tpch.lineitem (l_suppkey);
CREATE INDEX o_orderdate_idx  ON tpch.orders   (o_orderdate);
CREATE INDEX o_custkey_idx    ON tpch.orders   (o_custkey);
CREATE INDEX ps_suppkey_idx   ON tpch.partsupp (ps_suppkey);
CREATE INDEX c_nationkey_idx  ON tpch.customer (c_nationkey);
CREATE INDEX p_type_idx       ON tpch.part     (p_type);
CREATE INDEX p_brand_idx      ON tpch.part     (p_brand);
CREATE INDEX s_nationkey_idx  ON tpch.supplier (s_nationkey);
CREATE INDEX n_regionkey_idx  ON tpch.nation   (n_regionkey);

-- ---- OLTP ----
ALTER TABLE oltp.users        ADD PRIMARY KEY (id);
ALTER TABLE oltp.customers    ADD PRIMARY KEY (id);
ALTER TABLE oltp.products     ADD PRIMARY KEY (id);
ALTER TABLE oltp.categories   ADD PRIMARY KEY (id);
ALTER TABLE oltp.orders       ADD PRIMARY KEY (id);
ALTER TABLE oltp.order_items  ADD PRIMARY KEY (id);
ALTER TABLE oltp.transactions ADD PRIMARY KEY (id);
ALTER TABLE oltp.logs         ADD PRIMARY KEY (id);

CREATE INDEX users_email_idx    ON oltp.users (email);
CREATE INDEX users_region_idx   ON oltp.users (region, status);
CREATE INDEX cust_mkt_idx       ON oltp.customers (mktsegment);
CREATE INDEX prod_cat_idx       ON oltp.products (category_id);
CREATE INDEX prod_price_idx     ON oltp.products (price);
CREATE INDEX ord_user_idx       ON oltp.orders (user_id, created_at DESC);
CREATE INDEX ord_cust_idx       ON oltp.orders (customer_id);
CREATE INDEX ord_status_idx     ON oltp.orders (status);
CREATE INDEX oi_order_idx       ON oltp.order_items (order_id);
CREATE INDEX oi_prod_idx        ON oltp.order_items (product_id);
CREATE INDEX tx_order_idx       ON oltp.transactions (order_id);
CREATE INDEX tx_user_idx        ON oltp.transactions (user_id, created_at DESC);
CREATE INDEX log_user_idx       ON oltp.logs (user_id, created_at DESC);
CREATE INDEX log_level_idx      ON oltp.logs (level);

ANALYZE;
\echo 'INDEXES_CREATED'
