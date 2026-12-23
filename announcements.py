"""CNINFO incremental collector for Shanghai, Shenzhen and Beijing A shares."""

import os
import sys

if os.name == "nt" and os.path.isdir(os.path.join(sys.prefix, "conda-meta")):
    os.environ["PATH"] = (
        sys.prefix + ";" + sys.prefix + "\\Library\\bin;" + os.environ["PATH"]
    )
import argparse
import hashlib
import html
import http.client
import json
import re
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import zlib
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pypdfium2 as pdf

ROOT = Path(__file__).absolute().parent
DATA = ROOT / "公告数据"
CN = timezone(timedelta(hours=8))
CALENDAR_SCOPE = "沪深北A股"
MARKETS = {"sh": "沪市", "sz": "深市", "bj": "北交所"}
MAX_BYTES = 96 * 1024 * 1024


def market_list():
    roster = json.loads((ROOT / "data/market-list.json").read_text("utf8"))
    groups = roster["groups"]
    codes = [code for market in MARKETS for code in groups[market]]
    if any(not groups[m] for m in MARKETS) or len(codes) != len(set(codes)):
        raise ValueError("全市场名单不完整或有重叠")
    return roster


def baskets():
    hs, zz = [
        json.loads((ROOT / "data" / f).read_text("utf8"))
        for f in ("watchlist.json", "csi1000.json")
    ]
    if len(hs) != 300 or len(zz) != 1000 or len(set(hs) | set(zz)) != 1300:
        raise ValueError("两组名单不完整或有重叠")
    return hs, zz


def now():
    return datetime.now(CN).isoformat(timespec="seconds")


def connect(path):
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS docs(
      code TEXT, aid TEXT, name TEXT, title TEXT, day TEXT, url TEXT, bytes_hint INTEGER,
      added TEXT, updated TEXT, state TEXT DEFAULT '待解析', tries INTEGER DEFAULT 0,
      sha TEXT, pages BLOB, pagecount INTEGER, label TEXT, hits TEXT, error TEXT,
      PRIMARY KEY(code,aid));
    CREATE TABLE IF NOT EXISTS runs(
      id INTEGER PRIMARY KEY, started TEXT, finished TEXT, since TEXT, until TEXT,
      checked INTEGER DEFAULT 0, found INTEGER DEFAULT 0, added INTEGER DEFAULT 0,
      revised INTEGER DEFAULT 0, parsed INTEGER DEFAULT 0, errors TEXT DEFAULT '');
    """)
    if "scope" not in {row["name"] for row in db.execute("PRAGMA table_info(runs)")}:
        db.execute("ALTER TABLE runs ADD COLUMN scope TEXT NOT NULL DEFAULT ''")
    if "universe" not in {row["name"] for row in db.execute("PRAGMA table_info(runs)")}:
        db.execute("ALTER TABLE runs ADD COLUMN universe INTEGER NOT NULL DEFAULT 0")
    return db


local = threading.local()


def get(url, body=None):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or u.netloc not in (
        "www.cninfo.com.cn",
        "static.cninfo.com.cn",
    ):
        raise ValueError("地址不在公开来源列表")
    if not hasattr(local, "pool"):
        local.pool = {}
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.cninfo.com.cn/"}
    if body:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    for i in range(3):
        if u.netloc not in local.pool:
            local.pool[u.netloc] = http.client.HTTPSConnection(u.netloc, timeout=25)
        conn = local.pool[u.netloc]
        try:
            conn.request("POST" if body else "GET", u.path, body, headers)
            with conn.getresponse() as reply:
                if reply.status != 200:
                    raise urllib.error.HTTPError(
                        url, reply.status, reply.reason, reply.headers, None
                    )
                buf = reply.read(MAX_BYTES + 1)
            if not buf or len(buf) > MAX_BYTES:
                conn.close()
                raise ValueError("附件为空" if not buf else "附件超过 96 MiB")
            return buf
        except urllib.error.HTTPError as e:
            conn.close()
            if i == 2 or e.code in (403, 429, 404):
                raise
        except (OSError, http.client.HTTPException):
            conn.close()
            if i == 2:
                raise
        time.sleep(2 + 3 * i)


def query(plate, allowed, day):
    received = set()
    for page in range(1, 501):
        data = dict(
            pageNum=page,
            pageSize=30,
            column="szse",
            tabName="fulltext",
            searchkey="",
            stock="",
            category="",
            seDate=f"{day}~{day}",
            plate=plate,
            isHLtitle="false",
        )
        time.sleep(0.65)
        j = json.loads(
            get(
                "https://www.cninfo.com.cn/new/hisAnnouncement/query",
                urllib.parse.urlencode(data).encode(),
            )
        )
        total = int(j["totalAnnouncement"])
        rows = j["announcements"] or []
        for a in rows:
            c = str(a["secCode"])
            aid = str(a["announcementId"])
            if not aid.isdigit():
                raise ValueError("无效公告编号")
            key = (c, aid)
            if key in received:
                continue
            received.add(key)
            if c not in allowed:
                continue
            path = a.get("adjunctUrl") or ""
            disclosed = (
                datetime.fromtimestamp(int(a["announcementTime"]) / 1000, CN)
                .date()
                .isoformat()
            )
            if disclosed != day:
                raise ValueError("公告时间超出窗口")
            url = (
                "https://static.cninfo.com.cn/" + path
                if re.fullmatch(r"finalpage/[\d-]+/[\w.-]+\.[a-zA-Z0-9]+", path)
                else ""
            )
            title = html.unescape(re.sub("<[^>]+>", "", a["announcementTitle"])).strip()
            yield (
                c,
                aid,
                a["secName"],
                title,
                disclosed,
                url,
                int(a.get("adjunctSize") or 0),
            )
        if not j["hasMore"]:
            if len(received) < total:
                raise ValueError(f"列表不完整 {len(received)}/{total}")
            return
        if not rows:
            raise ValueError("分页意外中断")
    raise ValueError("分页超过上限")


def put(db, row):
    prev = db.execute(
        "SELECT title,url,bytes_hint FROM docs WHERE code=? AND aid=?", row[:2]
    ).fetchone()
    if prev and tuple(prev) == (row[3], row[5], row[6]):
        return "same"
    db.execute(
        """INSERT INTO docs(code,aid,name,title,day,url,bytes_hint,added,updated)
    VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(code,aid) DO UPDATE SET
    title=excluded.title,url=excluded.url,day=excluded.day,bytes_hint=excluded.bytes_hint,
    updated=excluded.updated,state='待解析',tries=0,sha=NULL,pages=NULL,pagecount=NULL,
    label=NULL,hits=NULL,error=NULL""",
        (*row, now(), now()),
    )
    return "revised" if prev else "added"


def window(db, day):
    prev = db.execute(
        "SELECT max(until) FROM runs WHERE scope=? AND checked=universe AND universe>0",
        (CALENDAR_SCOPE,),
    ).fetchone()[0]
    first = db.execute(
        "SELECT min(since) FROM runs WHERE scope=?", (CALENDAR_SCOPE,)
    ).fetchone()[0]
    start = day
    if prev:
        start = max(
            date.fromisoformat(first),
            min(day - timedelta(days=2), date.fromisoformat(prev) - timedelta(days=1)),
        )
    elif first:
        start = min(day, date.fromisoformat(first))
    return start.isoformat(), day.isoformat()


def collect(db):
    groups = market_list()["groups"]
    total = sum(map(len, groups.values()))
    start, end = window(db, datetime.now(CN).date())
    rid = db.execute(
        "INSERT INTO runs(started,since,until,scope,universe) VALUES(?,?,?,?,?)",
        (now(), start, end, CALENDAR_SCOPE, total),
    ).lastrowid
    db.commit()
    print("查询区间", start, end, flush=True)
    errors = []
    counts = {"same": 0, "added": 0, "revised": 0}
    checked = 0
    for market, name in MARKETS.items():
        try:
            current = date.fromisoformat(start)
            while current.isoformat() <= end:
                rows = list(query(market, groups[market], current.isoformat()))
                with db:
                    for row in rows:
                        counts[put(db, row)] += 1
                print(name, current, len(rows), flush=True)
                current += timedelta(days=1)
            checked += len(groups[market])
        except Exception as e:
            errors.append(f"{name} {current}：{e}")
            if getattr(e, "code", None) in (403, 429):
                break
        finally:
            with db:
                db.execute(
                    "UPDATE runs SET checked=?,found=?,added=?,revised=?,errors=? WHERE id=?",
                    (
                        checked,
                        sum(counts.values()),
                        counts["added"],
                        counts["revised"],
                        " / ".join(errors),
                        rid,
                    ),
                )
    return rid


AI = re.compile(
    r"人工智能|大模型|智能体|机器学习|机器视觉|深度学习|神经网络|智算|智能算力|大语言模型|具身智能|自然语言处理|生成式AI|(?<![A-Za-z])(?:AI(?:GC|oT|DC|PC)?|GPT|LLM|DeepSeek|ChatGPT)(?![A-Za-z])",
    re.I,
)
BIZ = re.compile(
    "实现收入|收入|销售额|签约|中标|订单|交付|批量供货|签订|出货|落地|上市销售|量产|营收|付费客户"
)
PLAN = re.compile(
    "拟|计划|预计|可能|有望|意向|尚未|暂无|未产生|没有|风险提示|量产能力|探索|可进一步|未签|不涉及|未实现|不确定"
)
LABELS = ["经营线索", "预期或限制", "产业投资", "AI 提及", "背景资料"]


def screen(pages, title=""):
    hits = []
    for p, t in enumerate(pages, 1):
        last = -1
        for m in AI.finditer(t):
            i = m.start()
            if i < last:
                continue
            if (
                i == 0
                and m.group().upper() in ("LLM", "AI")
                and re.match(r"[>》].{0,15}律师事务所", t[m.end() :])
            ):
                continue
            a = max(0, i - 95, t.rfind("。", 0, i) + 1)
            b = t.find("。", i)
            last = min(i + 165, b + 1 if b != -1 else len(t))
            snippet = t[a:last]
            if len(snippet) < 4:
                continue
            clause = re.split("[；;。]", t[a:i])[-1] + re.split("[；;。]", t[i:last])[0]
            action = BIZ.search(clause)
            flag = "经营线索" if action else "AI 提及"
            if PLAN.search(clause):
                flag = "预期或限制"
            if (
                re.search("经营范围|一般项目[：:]|简历如下|营业执照", snippet)
                or snippet.count("；") >= 5
            ):
                flag = "背景资料"
            if re.search("基金|共同投资|对外投资", title):
                flag = "产业投资"
            hits.append((flag, p, snippet))
    hits.sort(key=lambda h: LABELS.index(h[0]))
    return (hits[0][0] if hits else "未命中"), hits[:8]


def parse_pdf(buf):
    if b"%PDF" not in buf[:512]:
        raise ValueError("附件不是有效 PDF")
    pages = []
    with closing(pdf.PdfDocument(buf)) as doc:
        for page in doc:
            tp = page.get_textpage()
            pages.append(re.sub(r"\s+", "", tp.get_text_range()))
            tp.close()
            page.close()
    return pages


def ingest(db, row, buf):
    digest = hashlib.sha256(buf).hexdigest()
    cached = db.execute(
        "SELECT pages FROM docs WHERE sha=? AND state='已解析' LIMIT 1", (digest,)
    ).fetchone()
    if cached:
        packed = cached["pages"]
        pages = json.loads(zlib.decompress(packed))
    else:
        pages = parse_pdf(buf)
        packed = zlib.compress(json.dumps(pages, ensure_ascii=False).encode())
    label, hits = screen(pages, row["title"])
    state = "已解析" if sum(map(len, pages)) >= 35 else "文本不足"
    if state != "已解析":
        label = state
    with db:
        db.execute(
            """UPDATE docs SET state=?,tries=tries+1,error='',sha=?,pages=?,pagecount=?,
            label=?,hits=?,updated=? WHERE code=? AND aid=?""",
            (
                state,
                digest,
                packed,
                len(pages),
                label,
                json.dumps(hits, ensure_ascii=False),
                now(),
                row["code"],
                row["aid"],
            ),
        )


def process(db, rid, finish=True):
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor

    todo = db.execute(
        """SELECT code,aid,url,title FROM docs WHERE state='待解析' OR
        (state='下载失败' AND (tries<3 OR substr(updated,1,10)<?))
        ORDER BY day DESC,aid DESC""",
        (now()[:10],),
    ).fetchall()
    print("待下载", len(todo), flush=True)
    completed = 0
    # Overlap network waits only. PDFium must run in a single thread.
    with ThreadPoolExecutor(3) as executor:
        waiting = deque()
        urls = {}

        def consume():
            nonlocal completed
            row, f = waiting.popleft()
            try:
                ingest(db, row, f.result())
                completed += 1
                if completed % 25 == 0:
                    print("已处理", completed, flush=True)
            except Exception as e:
                with db:
                    db.execute(
                        """UPDATE docs SET state='下载失败',error=?,tries=tries+1,updated=?
                        WHERE code=? AND aid=?""",
                        (str(e)[:180], now(), row["code"], row["aid"]),
                    )
                if getattr(e, "code", None) in (403, 429):
                    raise
            finally:
                if not any(item[0]["url"] == row["url"] for item in waiting):
                    urls.pop(row["url"], None)

        try:
            for row in todo:
                url = row["url"]
                if not re.fullmatch(
                    r"https://static\.cninfo\.com\.cn/finalpage/[\d-]+/[\w.-]+\.[pP][dD][fF]",
                    url,
                ):
                    with db:
                        db.execute(
                            "UPDATE docs SET state='非PDF' WHERE code=? AND aid=?",
                            (row["code"], row["aid"]),
                        )
                    continue
                if url not in urls:
                    time.sleep(0.3)
                    urls[url] = executor.submit(get, url)
                waiting.append((row, urls[url]))
                if len(waiting) >= 3:
                    consume()
            while waiting:
                consume()
        except Exception as e:
            db.execute(
                "UPDATE runs SET errors=errors||? WHERE id=?",
                (" 附件处理暂停 " + str(e), rid),
            )
    with db:
        db.execute(
            "UPDATE runs SET parsed=parsed+?,finished=? WHERE id=?",
            (completed, now() if finish else None, rid),
        )
    print(
        dict(db.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()), flush=True
    )


def scan_pages(buf, exe):
    pages = []
    with closing(pdf.PdfDocument(buf)) as doc:
        for start in range(0, len(doc), 25):
            with tempfile.TemporaryDirectory() as folder:
                batch = range(start, min(start + 25, len(doc)))
                for i in batch:
                    page = doc[i]
                    bmp = page.render(scale=min(2.3, 2000 / max(page.get_size())))
                    bmp.to_pil().save(Path(folder) / f"{i}.png")
                    bmp.close()
                    page.close()
                subprocess.run(
                    [str(exe), folder],
                    check=True,
                    timeout=180,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                pages.extend(
                    re.sub(
                        r"\s+", "", (Path(folder) / f"{i}.png.txt").read_text("utf8")
                    )
                    for i in batch
                )
    return pages


def ocr_pending(db):
    exe = ROOT / "LocalOcr.exe"
    if os.name != "nt" or not exe.is_file():
        return
    rows = db.execute(
        """SELECT * FROM docs WHERE state='文本不足' AND pagecount>=1
        AND (error='' OR substr(updated,1,10)<?) ORDER BY day DESC""",
        (now()[:10],),
    ).fetchall()
    for row in rows:
        key = row["code"], row["aid"]
        try:
            buf = get(row["url"])
            if hashlib.sha256(buf).hexdigest() != row["sha"]:
                raise ValueError("PDF 已变化")
            pages = scan_pages(buf, exe)
            if len(pages) != row["pagecount"]:
                raise ValueError("OCR 页数不符")
            if sum(map(len, pages)) < 35:
                raise ValueError("OCR 文字不足")
            label, hits = screen(pages, row["title"])
            with db:
                db.execute(
                    """UPDATE docs SET state='OCR已解析',pages=?,label=?,hits=?,updated=?,error=''
                    WHERE code=? AND aid=?""",
                    (
                        zlib.compress(json.dumps(pages, ensure_ascii=False).encode()),
                        label,
                        json.dumps(hits, ensure_ascii=False),
                        now(),
                        *key,
                    ),
                )
            print("OCR", key, label, flush=True)
        except Exception as e:
            print(key, str(e), flush=True)
            with db:
                db.execute(
                    "UPDATE docs SET error=?,updated=? WHERE code=? AND aid=?",
                    (str(e)[:180], now(), *key),
                )
            if getattr(e, "code", 0) in (403, 429):
                break


def rescreen(db):
    with db:
        for row in db.execute(
            "SELECT * FROM docs WHERE state IN ('已解析','OCR已解析')"
        ):
            label, hits = screen(
                json.loads(zlib.decompress(row["pages"])), row["title"]
            )
            db.execute(
                "UPDATE docs SET label=?,hits=? WHERE code=? AND aid=?",
                (label, json.dumps(hits, ensure_ascii=False), row["code"], row["aid"]),
            )


def report_evidence():
    """Extract a page-checked quotation from each available offline report."""
    desk = ROOT / "demo/desk.html"
    if not desk.is_file():
        return {}
    payload = desk.read_text("utf8").split("/* DESK_DATA */", 1)[1].lstrip()
    records = json.JSONDecoder().raw_decode(payload)[0]["db"]
    evidence = {}
    for record in records:
        answer = record.get("b") or record.get("a")
        if not answer or not answer.get("i"):
            continue
        page, paragraph = record["segs"][answer["i"] - 1]
        if answer["q"] in paragraph:
            evidence[record["c"]] = dict(
                page=page,
                quote=answer["q"],
                url=record["url"],
                period="2026 年半年报" if record["h"] else "2025 年报",
            )
    return evidence


def render(db):
    roster = market_list()
    markets = {
        code: market for market, codes in roster["groups"].items() for code in codes
    }
    docs = []
    for row in db.execute("""SELECT code,aid,name,day,title,url,state,label,hits,pagecount,error,
                              CASE WHEN hits<>'[]' THEN pages END AS source
                              FROM docs ORDER BY day DESC,aid DESC,code"""):
        item = dict(row)
        if item["code"] not in markets:
            continue
        source = item.pop("source")
        item["hits"] = json.loads(item["hits"] or "[]")
        if item["hits"]:
            pages = json.loads(zlib.decompress(source))
            if any(
                not (1 <= p <= len(pages) and q in pages[p - 1])
                for _, p, q in item["hits"]
            ):
                raise ValueError("摘录与本地页文本不一致 " + item["aid"])
        docs.append(item)
    last = db.execute(
        "SELECT * FROM runs WHERE scope=? ORDER BY id DESC LIMIT 1", (CALENDAR_SCOPE,)
    ).fetchone()
    hs, zz = baskets()
    payload = dict(
        run=dict(last) if last else None,
        docs=docs,
        labels=LABELS,
        hs=list(hs),
        zz=list(zz),
        markets=markets,
        names={code: name for group in roster["groups"].values() for code, name in group.items()},
        reports=report_evidence(),
        marketNames=MARKETS,
        asof=roster["asof"],
    )
    template = (
        (ROOT / "templates/radar.html")
        .read_text("utf8")
        .replace("__COVERAGE__", "当前显示本机采集的公告。首轮从运行日开始。")
    )
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    temp = ROOT / "radar.tmp"
    temp.write_text(template.replace("__DATA__", raw), "utf8")
    temp.replace(ROOT / "demo/live.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline", action="store_true", help="仅重筛本地文本并更新网页"
    )
    args = parser.parse_args()
    if args.offline and not (DATA / "news.sqlite").is_file():
        parser.error(
            "首次使用请打开 demo/radar.html，或运行 python announcements.py 建立本地库。"
        )
    DATA.mkdir(exist_ok=True)
    with (
        (DATA / "sync.lock").open("a+b") as lock,
        closing(connect(DATA / "news.sqlite")) as db,
    ):
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        if args.offline:
            rescreen(db)
            render(db)
            return 0
        rid = collect(db)
        try:
            process(db, rid, finish=False)
            ocr_pending(db)
        except Exception as e:
            with db:
                db.execute(
                    "UPDATE runs SET errors=errors||? WHERE id=?",
                    (" 处理异常 " + str(e), rid),
                )
        with db:
            db.execute("UPDATE runs SET finished=? WHERE id=?", (now(), rid))
        render(db)
        run = db.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
        return int(bool(run["errors"]) or run["checked"] != run["universe"])


if __name__ == "__main__":
    sys.exit(main())
