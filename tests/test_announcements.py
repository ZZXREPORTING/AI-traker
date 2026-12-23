import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from announcements import (
    CALENDAR_SCOPE,
    baskets,
    collect,
    connect,
    date,
    json,
    market_list,
    parse_pdf,
    pdf,
    put,
    query,
    scan_pages,
    screen,
    window,
)


class Announcements(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)

    def test_revision_resets_evidence(self):
        row = ("000001", "10", "样本", "标题", "2026-12-20", "url", 8)
        self.assertEqual(put(self.db, row), "added")
        self.db.execute("UPDATE docs SET label='经营线索',state='已解析',hits='[]'")
        self.assertEqual(put(self.db, row), "same")
        self.assertEqual(put(self.db, (*row[:-1], 9)), "revised")
        self.assertEqual(
            [tuple(r) for r in self.db.execute("SELECT state,label,hits FROM docs")],
            [("待解析", None, None)],
        )

    def test_baskets(self):
        hs, zz = baskets()
        self.assertEqual((len(hs), len(zz), len(set(hs) | set(zz))), (300, 1000, 1300))
        for code in (*hs, *zz):
            self.assertRegex(code, r"^[0-9]{6}$")

    @patch("builtins.print")
    @patch("announcements.query")
    def test_collection_includes_three_markets_once(self, query, quiet):
        query.return_value = []
        rid = collect(self.db)
        groups = market_list()["groups"]
        hs, zz = baskets()
        self.assertEqual(
            {call.args[0]: call.args[1] for call in query.call_args_list}, groups
        )
        total = sum(map(len, groups.values()))
        self.assertTrue((hs.keys() | zz.keys()) <= set().union(*groups.values()))
        self.assertEqual(
            self.db.execute("SELECT checked FROM runs WHERE id=?", (rid,)).fetchone()[
                0
            ],
            total,
        )

    def test_dates(self):
        d = date(2026, 12, 23)
        self.assertEqual(window(self.db, d)[0], "2026-12-23")
        self.db.execute(
            "INSERT INTO runs(finished,checked,until) VALUES('ok',300,'2026-12-22')"
        )
        self.assertEqual(window(self.db, d)[0], "2026-12-23")
        self.db.execute(
            "INSERT INTO runs(scope,since,until,universe,checked) VALUES(?,?,?,?,?)",
            (CALENDAR_SCOPE, "2026-12-23", "2026-12-23", 5500, 5500),
        )
        self.db.execute(
            "INSERT INTO runs(scope,since,until,universe,checked) VALUES(?,?,?,?,?)",
            (CALENDAR_SCOPE, "2026-12-23", "2026-12-27", 5500, 5400),
        )
        self.assertEqual(window(self.db, date(2026, 12, 27))[0], "2026-12-23")

    def test_rules(self):
        self.assertEqual(
            screen(["已收到人工智能服务器项目的中标通知。"])[0], "经营线索"
        )
        self.assertEqual(screen(["人工智能项目尚未产生收入。"])[0], "预期或限制")
        self.assertEqual(screen(["人工智能订单。"], "成立产业基金")[0], "产业投资")
        self.assertEqual(screen(["公司营业收入增长；部署AI工具。"])[0], "AI 提及")
        self.assertEqual(screen(["经营范围：人工智能技术开发。"])[0], "背景资料")
        self.assertEqual(screen(["LLM>某律师事务所"])[0], "未命中")
        self.assertEqual(screen(["MAIL"])[0], "未命中")
        self.assertEqual(screen(["第一页", "研发大模型。"])[1][0][1], 2)

    @patch("announcements.subprocess.run")
    def test_scan_batches_keep_page_order(self, run):
        sizes = []

        def recognize(cmd, **kwargs):
            images = list(Path(cmd[1]).glob("*.png"))
            sizes.append(len(images))
            for image in images:
                image.with_suffix(".png.txt").write_text(image.stem, "utf8")

        run.side_effect = recognize
        buf = BytesIO()
        with closing(pdf.PdfDocument.new()) as doc:
            for _ in range(61):
                doc.new_page(12, 12).close()
            doc.save(buf)
        self.assertEqual(len(parse_pdf(buf.getvalue())), 61)
        self.assertEqual(scan_pages(buf.getvalue(), "ocr"), list(map(str, range(61))))
        self.assertEqual(sizes, [25, 25, 11])

    @patch("announcements.time.sleep")
    @patch("announcements.get")
    def test_incomplete_page(self, get, sleep):
        get.return_value = json.dumps(
            dict(totalAnnouncement=1, announcements=[], hasMore=False)
        )
        with self.assertRaisesRegex(ValueError, "列表不完整"):
            list(query("sz", {"000001"}, "2026-12-23"))

    @patch("announcements.time.sleep")
    @patch("announcements.get")
    def test_pagination_counts_securities_outside_universe(self, get, sleep):
        get.side_effect = [
            json.dumps(
                dict(
                    totalAnnouncement=2,
                    hasMore=True,
                    announcements=[dict(secCode="200001", announcementId="101")],
                )
            ),
            json.dumps(
                dict(
                    totalAnnouncement=2,
                    hasMore=False,
                    announcements=[
                        dict(
                            secCode="000001",
                            announcementId="102",
                            secName="样本",
                            announcementTime=1797868800000,
                            announcementTitle="公告",
                        )
                    ],
                )
            ),
        ]
        rows = list(query("sz", {"000001"}, "2026-12-22"))
        self.assertEqual([r[:2] for r in rows], [("000001", "102")])
