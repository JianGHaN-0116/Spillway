-- =====================================================================
-- DASFAA 2027 : experimental database schema
--   schema tpch : TPC-H SF1   -> analytical / high-cost legitimate workload
--   schema oltp : business OLTP -> low/medium-cost legitimate workload
-- Big tables are UNLOGGED to speed up bulk loading (single-machine
-- experimental platform, data is regenerated from a fixed seed).
-- =====================================================================
\set ON_ERROR_STOP on

DROP SCHEMA IF EXISTS tpch CASCADE;
DROP SCHEMA IF EXISTS oltp CASCADE;
CREATE SCHEMA tpch;
CREATE SCHEMA oltp;

-- --------------------------- TPC-H -----------------------------------
CREATE TABLE tpch.region   (r_regionkey INTEGER, r_name CHAR(25), r_comment VARCHAR(152));
CREATE TABLE tpch.nation   (n_nationkey INTEGER, n_name CHAR(25), n_regionkey INTEGER, n_comment VARCHAR(152));
CREATE TABLE tpch.part     (p_partkey INTEGER, p_name VARCHAR(55), p_mfgr CHAR(25), p_brand CHAR(10),
                            p_type VARCHAR(25), p_size INTEGER, p_container CHAR(10),
                            p_retailprice NUMERIC(15,2), p_comment VARCHAR(23));
CREATE TABLE tpch.supplier (s_suppkey INTEGER, s_name CHAR(25), s_address VARCHAR(40), s_nationkey INTEGER,
                            s_phone CHAR(15), s_acctbal NUMERIC(15,2), s_comment VARCHAR(101));
CREATE TABLE tpch.partsupp (ps_partkey INTEGER, ps_suppkey INTEGER, ps_availqty INTEGER,
                            ps_supplycost NUMERIC(15,2), ps_comment VARCHAR(199));
CREATE TABLE tpch.customer (c_custkey INTEGER, c_name VARCHAR(25), c_address VARCHAR(40), c_nationkey INTEGER,
                            c_phone CHAR(15), c_acctbal NUMERIC(15,2), c_mktsegment CHAR(10), c_comment VARCHAR(117));
CREATE UNLOGGED TABLE tpch.orders   (o_orderkey BIGINT, o_custkey INTEGER, o_orderstatus CHAR(1),
                            o_totalprice NUMERIC(15,2), o_orderdate DATE, o_orderpriority CHAR(15),
                            o_clerk CHAR(15), o_shippriority INTEGER, o_comment VARCHAR(79));
CREATE UNLOGGED TABLE tpch.lineitem (l_orderkey BIGINT, l_partkey INTEGER, l_suppkey INTEGER, l_linenumber INTEGER,
                            l_quantity NUMERIC(15,2), l_extendedprice NUMERIC(15,2), l_discount NUMERIC(15,2),
                            l_tax NUMERIC(15,2), l_returnflag CHAR(1), l_linestatus CHAR(1), l_shipdate DATE,
                            l_commitdate DATE, l_receiptdate DATE, l_shipinstruct CHAR(25), l_shipmode CHAR(10),
                            l_comment VARCHAR(44));

-- --------------------------- OLTP ------------------------------------
CREATE TABLE oltp.users (
    id BIGINT, name VARCHAR(64), email VARCHAR(96), region VARCHAR(24),
    status SMALLINT, balance NUMERIC(12,2), created_at TIMESTAMP);
CREATE TABLE oltp.customers (
    id BIGINT, name VARCHAR(64), mktsegment VARCHAR(16), nation VARCHAR(24),
    acctbal NUMERIC(12,2), created_at TIMESTAMP);
CREATE TABLE oltp.categories (id INTEGER, name VARCHAR(48));
CREATE TABLE oltp.products (
    id BIGINT, name VARCHAR(96), category_id INTEGER, price NUMERIC(10,2),
    stock INTEGER, updated_at TIMESTAMP);
CREATE UNLOGGED TABLE oltp.orders (
    id BIGINT, user_id BIGINT, customer_id BIGINT, status SMALLINT,
    amount NUMERIC(12,2), created_at TIMESTAMP);
CREATE UNLOGGED TABLE oltp.order_items (
    id BIGINT, order_id BIGINT, product_id BIGINT, qty INTEGER, price NUMERIC(10,2));
CREATE UNLOGGED TABLE oltp.transactions (
    id BIGINT, order_id BIGINT, user_id BIGINT, amount NUMERIC(12,2),
    ttype SMALLINT, created_at TIMESTAMP);
CREATE UNLOGGED TABLE oltp.logs (
    id BIGINT, user_id BIGINT, level SMALLINT, message VARCHAR(120), created_at TIMESTAMP);

\echo 'SCHEMA_CREATED'
