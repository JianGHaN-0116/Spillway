-- =====================================================================
-- DASFAA 2027 : MySQL 8 experimental schema (engine portability study)
--   database tpch : TPC-H SF1   -> analytical / high-cost legitimate work
--   database oltp : business OLTP -> low/medium-cost legitimate work
-- Mirrors setup/schema.sql; only oltp.logs uses AUTO_INCREMENT (MySQL has
-- no sequence objects; the INSERT template omits the id column).
-- =====================================================================
CREATE DATABASE IF NOT EXISTS tpch DEFAULT CHARSET utf8mb4;
CREATE DATABASE IF NOT EXISTS oltp DEFAULT CHARSET utf8mb4;
USE tpch;

DROP TABLE IF EXISTS region;
DROP TABLE IF EXISTS nation;
DROP TABLE IF EXISTS part;
DROP TABLE IF EXISTS supplier;
DROP TABLE IF EXISTS partsupp;
DROP TABLE IF EXISTS customer;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS lineitem;

CREATE TABLE region   (r_regionkey INT, r_name CHAR(25), r_comment VARCHAR(152));
CREATE TABLE nation   (n_nationkey INT, n_name CHAR(25), n_regionkey INT, n_comment VARCHAR(152));
CREATE TABLE part     (p_partkey INT, p_name VARCHAR(55), p_mfgr CHAR(25), p_brand CHAR(10),
                       p_type VARCHAR(25), p_size INT, p_container CHAR(10),
                       p_retailprice DECIMAL(15,2), p_comment VARCHAR(23));
CREATE TABLE supplier (s_suppkey INT, s_name CHAR(25), s_address VARCHAR(40), s_nationkey INT,
                       s_phone CHAR(15), s_acctbal DECIMAL(15,2), s_comment VARCHAR(101));
CREATE TABLE partsupp (ps_partkey INT, ps_suppkey INT, ps_availqty INT,
                       ps_supplycost DECIMAL(15,2), ps_comment VARCHAR(199));
CREATE TABLE customer (c_custkey INT, c_name VARCHAR(25), c_address VARCHAR(40), c_nationkey INT,
                       c_phone CHAR(15), c_acctbal DECIMAL(15,2), c_mktsegment CHAR(10), c_comment VARCHAR(117));
-- primary keys are declared up-front: the TPC-H csv files arrive in key
-- order, so the clustered index is built by a sequential append.
CREATE TABLE orders   (o_orderkey BIGINT, o_custkey INT, o_orderstatus CHAR(1),
                       o_totalprice DECIMAL(15,2), o_orderdate DATE, o_orderpriority CHAR(15),
                       o_clerk CHAR(15), o_shippriority INT, o_comment VARCHAR(79),
                       PRIMARY KEY (o_orderkey));
CREATE TABLE lineitem (l_orderkey BIGINT, l_partkey INT, l_suppkey INT, l_linenumber INT,
                       l_quantity DECIMAL(15,2), l_extendedprice DECIMAL(15,2), l_discount DECIMAL(15,2),
                       l_tax DECIMAL(15,2), l_returnflag CHAR(1), l_linestatus CHAR(1), l_shipdate DATE,
                       l_commitdate DATE, l_receiptdate DATE, l_shipinstruct CHAR(25), l_shipmode CHAR(10),
                       l_comment VARCHAR(44),
                       PRIMARY KEY (l_orderkey, l_linenumber));

USE oltp;
DROP TABLE IF EXISTS logs;
DROP TABLE IF EXISTS transactions;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS users;

CREATE TABLE users (
    id BIGINT, name VARCHAR(64), email VARCHAR(96), region VARCHAR(24),
    status SMALLINT, balance DECIMAL(12,2), created_at DATETIME, PRIMARY KEY (id));
CREATE TABLE customers (
    id BIGINT, name VARCHAR(64), mktsegment VARCHAR(16), nation VARCHAR(24),
    acctbal DECIMAL(12,2), created_at DATETIME, PRIMARY KEY (id));
CREATE TABLE categories (id INT, name VARCHAR(48), PRIMARY KEY (id));
CREATE TABLE products (
    id BIGINT, name VARCHAR(96), category_id INT, price DECIMAL(10,2),
    stock INT, updated_at DATETIME, PRIMARY KEY (id));
CREATE TABLE orders (
    id BIGINT, user_id BIGINT, customer_id BIGINT, status SMALLINT,
    amount DECIMAL(12,2), created_at DATETIME, PRIMARY KEY (id));
CREATE TABLE order_items (
    id BIGINT, order_id BIGINT, product_id BIGINT, qty INT, price DECIMAL(10,2),
    PRIMARY KEY (id));
CREATE TABLE transactions (
    id BIGINT, order_id BIGINT, user_id BIGINT, amount DECIMAL(12,2),
    ttype SMALLINT, created_at DATETIME, PRIMARY KEY (id));
CREATE TABLE logs (
    id BIGINT AUTO_INCREMENT, user_id BIGINT, level SMALLINT,
    message VARCHAR(120), created_at DATETIME, PRIMARY KEY (id));
