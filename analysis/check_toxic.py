import json
import urllib.parse
import urllib.request

doi = "10.1145/3769762"
url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
with urllib.request.urlopen(url, timeout=30) as r:
    w = json.load(r)["message"]
print("title:", (w.get("title") or [""])[0])
print("authors:", ", ".join(
    (a.get("given", "") + " " + a.get("family", "")).strip()
    for a in w.get("author", [])))
print("venue:", (w.get("container-title") or [""])[0])
print("year:", (w.get("issued", {}).get("date-parts") or [[None]])[0][0],
      "| vol:", w.get("volume"), "| no:", w.get("issue"),
      "| pages:", w.get("page"))
