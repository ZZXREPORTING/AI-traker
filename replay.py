"""Replay the offline HTML's source matching. Does not call any model."""

import json
from collections import Counter
from pathlib import Path

from build import locate

here = Path(__file__).resolve().parent
page = (here / "demo/desk.html").read_text("utf8")
pack = json.JSONDecoder().raw_decode(page.split("/* DESK_DATA */", 1)[1].lstrip())[0]
db = pack["db"]
stats = Counter()
for d in db:
    for k in ["a", "b"]:
        if k not in d:
            continue
        r = d[k]
        i, why = locate(d["segs"], r["ids"], r["q"])
        if (i, why) != (r["i"], r["status"]):
            raise ValueError((d["c"], k))
        stats[why] += 1
        if why == "relocated":
            first = r["ids"][0]
            print(
                f"{d['c']} {d['n']} {k}: #{first} p.{d['segs'][first - 1][0]} -> #{i} p.{d['segs'][i - 1][0]}"
            )
    if "a" in d:
        stats["pairs"] += 1
        stats["diff"] += d["a"]["s"] != d["b"]["s"]
    stats["segs"] += len(d["segs"])
if len(db) != 300 or len(set(d["c"] for d in db)) != 300:
    raise ValueError("company count")
if any(pack["stat"].get(k) != v for k, v in stats.items()):
    raise ValueError("data mismatch")
if not (
    len(pack["sample"]) == len(set(pack["sample"])) == 50
    and set(pack["sample"]) <= {d["c"] for d in db if "a" in d}
):
    raise ValueError("invalid study sample")
print(dict(stats))
print(
    "同类比例 {:.2%}，此项不衡量分类正确率。".format(1 - stats["diff"] / stats["pairs"])
)
