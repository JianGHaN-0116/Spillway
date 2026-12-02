"""SQL normalisation + semantic feature extraction  (F_s).

The semantic feature vector is a pure function of the *query template*,
therefore it is computed once per template and cached.  This keeps the
per-query cost of semantic analysis negligible.
"""
import hashlib
import re

import sqlparse
from sqlparse.sql import Identifier, IdentifierList, Parenthesis, Function
from sqlparse.tokens import Keyword, DML, Punctuation, Name

from . import config

_LITERAL_NUM = re.compile(r"^[-+]?\d+(\.\d+)?$")


def _strip_comments(sql: str) -> str:
    return sqlparse.format(sql, strip_comments=True).strip().rstrip(";")


# one combined pass: single-quoted strings, numeric literals, line comments
_NORM_RE = re.compile(r"'[^']*'|\d+(?:\.\d+)?|--[^\n]*")
_WS_RE = re.compile(r"\s+")


def fast_normalize(sql: str) -> str:
    """Cheap literal-masking normalisation used on the hot path.

    sqlparse is far too slow to run per query (it costs ~1-3 ms); the full
    parse is only performed the first time a template is seen.
    """
    s = _NORM_RE.sub("?", sql)
    return _WS_RE.sub(" ", s).strip().lower().rstrip(";")


def template_id(sql: str) -> str:
    return hashlib.md5(fast_normalize(sql).encode()).hexdigest()[:12]


# --------------------------------------------------------------------------
def extract_tables(parsed) -> list:
    tables, seen = [], set()
    from_seen = False
    for tok in parsed.tokens:
        if tok.ttype is Keyword and tok.value.upper() in ("FROM", "JOIN", "INTO", "UPDATE"):
            from_seen = True
            continue
        if tok.is_whitespace or tok.ttype is Punctuation:
            if tok.ttype is Punctuation and tok.value == "," and from_seen:
                continue
            continue
        if from_seen:
            if isinstance(tok, Identifier):
                name = tok.get_real_name()
                if name and name not in seen:
                    seen.add(name)
                    tables.append(name)
            elif tok.ttype is Name:
                name = tok.value
                if name and name not in seen:
                    seen.add(name)
                    tables.append(name)
            from_seen = False
    return tables


def semantic_features(sql: str, tid: str) -> dict:
    """Return the semantic feature dictionary of a query."""
    s = _strip_comments(sql)
    parsed = sqlparse.parse(s)
    stmt = parsed[0] if parsed else None
    low = s.lower()

    qtype = "OTHER"
    if stmt is not None:
        for tok in stmt.tokens:
            if tok.ttype in (DML, Keyword) and tok.value.upper() in (
                    "SELECT", "INSERT", "UPDATE", "DELETE"):
                qtype = tok.value.upper()
                break
    if qtype == "OTHER":
        m = re.match(r"\s*(\w+)", low)
        if m:
            qtype = m.group(1).upper()

    tables = extract_tables(stmt) if stmt is not None else []
    n_tables = len(tables)

    n_joins = len(re.findall(r"\bjoin\b", low))
    n_sub = low.count("select") - 1
    has_subquery = 1 if n_sub > 0 else 0
    has_group = 1 if "group by" in low else 0
    has_order = 1 if "order by" in low else 0
    has_limit = 1 if re.search(r"\blimit\b", low) else 0
    has_agg = 1 if re.search(r"\b(sum|avg|count|min|max)\s*\(", low) else 0
    has_distinct = 1 if "distinct" in low else 0
    has_like = 1 if " like " in low else 0

    # predicates: split the WHERE clause on top level AND / OR
    n_pred = 0
    m = re.search(r"\bwhere\b(.*?)(\bgroup by\b|\border by\b|\blimit\b|$)", low, re.S)
    if m:
        clause = m.group(1)
        n_pred = max(1, len(re.split(r"\band\b|\bor\b", clause)))
    has_range = 1 if re.search(r"(>=|<=|between|>|<)", low) else 0

    # projection width (approximate: top level commas in the SELECT list)
    n_cols = 1
    m = re.match(r"\s*select\s+(.*?)\s+\bfrom\b", low, re.S)
    if m:
        sel = m.group(1)
        if sel.strip() != "*":
            depth, cnt = 0, 1
            for ch in sel:
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                elif ch == "," and depth == 0:
                    cnt += 1
            n_cols = cnt
        else:
            n_cols = 8  # SELECT * : unknown, use a conservative estimate

    sensitive = 1 if any(t.lower() in config.SENSITIVE_TABLES for t in tables) else 0

    # point query: single table, equality predicate on an id-like column
    point = 0
    if n_tables <= 1 and not has_group and not has_agg:
        if re.search(r"\b(id|user_id|order_id|product_id|customer_id|token|email)\s*=\s*", low):
            point = 1

    return {
        "template_id": tid,
        "qtype": qtype,
        "n_tables": n_tables,
        "n_joins": n_joins,
        "n_cols": n_cols,
        "has_subquery": has_subquery,
        "has_agg": has_agg,
        "has_group": has_group,
        "has_order": has_order,
        "has_limit": has_limit,
        "has_distinct": has_distinct,
        "has_like": has_like,
        "has_range": has_range,
        "n_pred": n_pred,
        "sensitive": sensitive,
        "point": point,
        "tables": tables,
    }


class SemanticCache:
    """Fast-normalised template lookup + per-template semantic features.

    Two-level cache so that the per-query cost is one regex pass plus two
    dict lookups; the expensive sqlparse analysis runs once per template.
    """

    def __init__(self):
        self._tid = {}      # fast normalised sql -> template id
        self._feat = {}     # template id -> semantic features
        self.n_parse = 0

    def analyze(self, sql):
        fn = fast_normalize(sql)
        tid = self._tid.get(fn)
        if tid is None:
            tid = hashlib.md5(fn.encode()).hexdigest()[:12]
            self._tid[fn] = tid
        f = self._feat.get(tid)
        if f is None:
            f = semantic_features(sql, tid)
            self._feat[tid] = f
            self.n_parse += 1
        return tid, f

    # backwards-compatible helper
    def get(self, sql, tid):
        _, f = self.analyze(sql)
        return f
