-- Indexes + planner statistics (MySQL port).
-- Deliberately only a *realistic subset* of indexes is created so that
-- analytical queries still perform large scans (which is what produces
-- the wide query-cost distribution the study relies on).
USE tpch;
ALTER TABLE region   ADD PRIMARY KEY (r_regionkey);
ALTER TABLE nation   ADD PRIMARY KEY (n_nationkey);
ALTER TABLE part     ADD PRIMARY KEY (p_partkey);
ALTER TABLE supplier ADD PRIMARY KEY (s_suppkey);
ALTER TABLE partsupp ADD PRIMARY KEY (ps_partkey, ps_suppkey);
ALTER TABLE customer ADD PRIMARY KEY (c_custkey);
CREATE INDEX li_shipdate_idx  ON lineitem (l_shipdate);
CREATE INDEX li_partkey_idx   ON lineitem (l_partkey);
CREATE INDEX li_suppkey_idx   ON lineitem (l_suppkey);
CREATE INDEX o_orderdate_idx  ON orders   (o_orderdate);
CREATE INDEX o_custkey_idx    ON orders   (o_custkey);
CREATE INDEX ps_suppkey_idx   ON partsupp (ps_suppkey);
CREATE INDEX c_nationkey_idx  ON customer (c_nationkey);
CREATE INDEX p_type_idx       ON part     (p_type);
CREATE INDEX p_brand_idx      ON part     (p_brand);
CREATE INDEX s_nationkey_idx  ON supplier (s_nationkey);
CREATE INDEX n_regionkey_idx  ON nation   (n_regionkey);

USE oltp;
-- oltp.customers / products / categories / users / orders / order_items /
-- transactions / logs already declare their PRIMARY KEY in mysql_schema.sql.

CREATE INDEX users_email_idx    ON users (email);
CREATE INDEX users_region_idx   ON users (region, status);
CREATE INDEX cust_mkt_idx       ON customers (mktsegment);
CREATE INDEX prod_cat_idx       ON products (category_id);
CREATE INDEX prod_price_idx     ON products (price);
CREATE INDEX ord_user_idx       ON orders (user_id, created_at);
CREATE INDEX ord_cust_idx       ON orders (customer_id);
CREATE INDEX ord_status_idx     ON orders (status);
CREATE INDEX oi_order_idx       ON order_items (order_id);
CREATE INDEX oi_prod_idx        ON order_items (product_id);
CREATE INDEX tx_order_idx       ON transactions (order_id);
CREATE INDEX tx_user_idx        ON transactions (user_id, created_at);
CREATE INDEX log_user_idx       ON logs (user_id, created_at);
CREATE INDEX log_level_idx      ON logs (level);

ANALYZE TABLE tpch.region, tpch.nation, tpch.part, tpch.supplier,
  tpch.partsupp, tpch.customer, tpch.orders, tpch.lineitem,
  oltp.users, oltp.customers, oltp.categories, oltp.products,
  oltp.orders, oltp.order_items, oltp.transactions, oltp.logs;
