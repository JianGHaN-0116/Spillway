import json
import urllib.request


def get(doi):
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)["message"]


def show(doi):
    try:
        w = get(doi)
    except Exception as e:
        print("### %s -> NOT FOUND (%s)" % (doi, e))
        return
    print("### %s" % doi)
    print("   title:", (w.get("title") or [""])[0])
    print("   authors:", ", ".join(
        (a.get("given", "") + " " + a.get("family", "")).strip()
        for a in w.get("author", [])))
    print("   venue:", (w.get("container-title") or [""])[0],
          "| year:", (w.get("issued", {}).get("date-parts") or [[None]])[0][0],
          "| vol:", w.get("volume"), "| no:", w.get("issue"),
          "| pages:", w.get("page"))


import urllib.parse  # noqa: E402

for d in ("10.1145/3626246.3653384", "10.1145/3626426.3653384",
          "10.14778/3785297.3785311"):
    show(d)

print("\n### search: ToxicSQL")
q = urllib.parse.quote("Are Your LLM-based Text-to-SQL Models Secure "
                       "backdoor attacks")
url = ("https://api.crossref.org/works?query.bibliographic=" + q +
       "&rows=3&select=title,container-title,issued,DOI")
with urllib.request.urlopen(url, timeout=30) as r:
    d = json.load(r)
for w in d["message"]["items"]:
    print("  -", (w.get("title") or [""])[0], "|",
          (w.get("container-title") or [""])[0], "|",
          (w.get("issued", {}).get("date-parts") or [[None]])[0][0], "|",
          w.get("DOI"))
