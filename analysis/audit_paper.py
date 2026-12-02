#!/usr/bin/env python3
"""Pre-submission audit of the LNCS paper.

Checks, in one pass:
  * `\\cite` keys vs `references.bib` entries  (undefined / orphan)
  * `\\label` vs `\\ref` across main.tex and tables.tex (dangling / unused)
  * left-over references to content that was removed from the paper
  * key-number macros that are defined but never used, and vice versa

Run from anywhere:  python dasfaa/analysis/audit_paper.py
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _find_paper():
    """`paper/` is a sibling of `dasfaa/` locally but sits *inside* it on the
    experiment server, so try both layouts before giving up."""
    for rel in ("../paper", "../../paper"):
        p = os.path.normpath(os.path.join(HERE, rel))
        if os.path.exists(os.path.join(p, "main.tex")):
            return p
    raise SystemExit("main.tex not found from %s" % HERE)


PAPER = _find_paper()


def read(name):
    with open(os.path.join(PAPER, name), encoding="utf-8") as f:
        return f.read()


def main():
    tex = read("main.tex")
    bib = read("references.bib")
    tables = read("tables.tex") if os.path.exists(
        os.path.join(PAPER, "tables.tex")) else ""
    numbers = read("numbers.tex") if os.path.exists(
        os.path.join(PAPER, "numbers.tex")) else ""

    cited = set()
    for m in re.finditer(r"\\cite\{([^}]*)\}", tex):
        cited.update(k.strip() for k in m.group(1).split(","))
    cited.discard("")
    defined = set(re.findall(r"@\w+\{([^,]+),", bib))

    print("cited keys      : %d" % len(cited))
    print("bib entries     : %d" % len(defined))
    undef = sorted(cited - defined)
    orph = sorted(defined - cited)
    print("UNDEFINED (cite but not in bib) : %s" % (undef or "none"))
    print("ORPHAN    (in bib but never cited): %s" % (orph or "none"))

    labels = re.findall(r"\\label\{([^}]*)\}", tex)
    labels += re.findall(r"\\label\{([^}]*)\}", tables)
    refs = set(re.findall(r"\\ref\{([^}]*)\}", tex))
    print()
    print("labels          : %d" % len(labels))
    print("DANGLING refs   : %s" % (sorted(refs - set(labels)) or "none"))
    # A `sec:` label that is never referenced is conventional and costs nothing;
    # an unused `eq:`/`fig:`/`tab:` label usually means a cross-reference was
    # deleted with its target still in place, so only those are worth reporting.
    unused = sorted(set(labels) - refs)
    unused_floats = [l for l in unused if not l.startswith("sec:")]
    print("UNUSED floats   : %s" % (unused_floats or "none"))
    print("unused sec: labels: %d (harmless)"
          % len([l for l in unused if l.startswith("sec:")]))

    # Content that was deliberately removed from the paper: a leftover
    # \input or \ref would be silently ignored (or break) if a .tex is lost.
    print()
    for token in ("tables_mysql", "sec:mysql", "RQ8", "ackname"):
        print("leftover %-14s: %d" % (token, tex.count(token)))

    # Macros defined in the preamble vs used in the body.
    pre, _, body = tex.partition("\\begin{document}")
    macros = set(re.findall(r"\\newcommand\{\\([A-Za-z]+)\}", pre + numbers))
    used = set(re.findall(r"\\([A-Za-z]+)", body + tables))
    print()
    print("UNUSED macros   : %s" % (sorted(macros - used) or "none"))
    missing = sorted(m for m in used if m.startswith(("dr", "fpr", "pCheap",
                                                      "pProp", "pNone",
                                                      "costly", "speedup",
                                                      "costCorr", "overhead",
                                                      "nTemplate", "nLegitUser",
                                                      "dbSize", "nRows",
                                                      "costlySqr"))
                     if m not in macros)
    print("MISSING macros  : %s" % (missing or "none"))

    # CFP hard limit: abstract up to 200 words.
    m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", tex, re.S)
    if m:
        a = re.sub(r"\\keywords.*", "", m.group(1), flags=re.S)
        a = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^{}]*\})?", " ", a)
        a = a.replace("~", " ").replace("---", " ").replace("--", " ")
        n = len([w for w in a.split() if re.search(r"[A-Za-z0-9]", w)])
        print()
        print("abstract words  : %d / 200  (margin %d)" % (n, 200 - n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
