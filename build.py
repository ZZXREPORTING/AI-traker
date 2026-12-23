"""Rebuild the offline research desk using only cached, public disclosures and model outputs."""

import argparse
import csv
import gzip
import json
import random
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def locate(segs, ids, quote):
    """Match stripped text, never select arbitrarily across repeated matches."""
    if (
        not ids
        or not quote.strip()
        or not all(type(n) == int and 1 <= n <= len(segs) for n in ids)
    ):
        return None, "invalid"
    if quote in segs[ids[0] - 1][1]:
        return ids[0], "exact"
    matches = [i for i, (_, t) in enumerate(segs, 1) if quote in t]
    if len(matches) == 1:
        return matches[0], "relocated"
    return None, "ambiguous" if matches else "missing"


def show(src):
    names = load(src / "stocks.json")
    reports = load(src / "index.json")
    out = []
    log = []
    stats = Counter()
    for c, name in names.items():
        data = load(src / "input" / f"{c}.json")
        segs = data["segs"]
        with gzip.open(src / "pages" / f"{c}.json.gz", "rt", encoding="utf-8") as f:
            raw = json.load(f)
        if len(raw) != data["pages"]:
            raise ValueError(c + " page count")
        cleaned = {}
        for p, t in segs:
            if p not in cleaned:
                cleaned[p] = re.sub(r"\s+", "", raw[p - 1])
            if not t or t not in cleaned[p]:
                raise ValueError((c, p, "page mismatch"))
        meta = reports[c]
        url = meta["url"]
        if not re.fullmatch(
            r"https://static\.cninfo\.com\.cn/finalpage/\d{4}-\d\d-\d\d/\d+\.[pP][dD][fF]",
            url,
        ):
            raise ValueError(url)
        rec = dict(c=c, n=name, url=url, h="半年" in meta["title"], segs=segs)
        stats["pages"] += len(raw)
        stats["segs"] += len(segs)
        for folder, round_id in [("model", "a"), ("review", "b")]:
            path = src / folder / f"{c}.json"
            if folder == "model" and not path.exists():
                continue
            r = load(path)["result"]
            ids = list(map(int, r["ids"]))
            q = r["quote"]
            i, reason = locate(segs, ids, q)
            stats[reason] += 1
            code = (
                "I" if round_id == "a" and r["type"] == "内部应用" else str(r["stage"])
            )
            if code not in list("543210IU"):
                raise ValueError((c, code))
            rec[round_id] = dict(
                s=code, t=r["summary"], ids=ids, q=q, i=i, status=reason
            )
            log.append(
                [
                    c,
                    name,
                    folder,
                    code,
                    reason,
                    ids[0],
                    segs[ids[0] - 1][0],
                    i,
                    segs[i - 1][0] if i else None,
                    q,
                    url,
                ]
            )
        if "a" in rec:
            stats["pairs"] += 1
            stats["diff"] += rec["a"]["s"] != rec["b"]["s"]
        out.append(rec)
    stats.update(companies=len(out), answers=len(log))
    if len(out) != 300 or len({r["url"] for r in out}) != 300:
        raise ValueError("sample")
    sample = random.Random(20261218).sample([r["c"] for r in out if "a" in r], 50)
    target = ROOT / "demo/desk.html"
    js = json.dumps(
        dict(db=out, stat=stats, sample=sample),
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", r"\u003c")
    target.write_text(
        (ROOT / "templates/desk.html").read_text("utf8").replace("/*PAYLOAD*/", js),
        "utf8",
    )
    with (ROOT / "data/引文核验明细.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        w = csv.writer(f)
        w.writerow(
            "证券代码 简称 轮次 归一类别 定位状态 首选编号 首选页 定位编号 定位页 引文 原文链接".split()
        )
        w.writerows(log)
    print(dict(stats))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path, help="研迹原项目的研究底稿目录")
    show(ap.parse_args().source)
