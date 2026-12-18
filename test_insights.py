import csv
import io
import json
import re
import sqlite3
import subprocess
import sys
import threading
import unittest
from html import unescape
from http.client import HTTPConnection
from pathlib import Path

from app import Server
from engine import build_database, export_csv, growth, normalize, report, synth_csv
from sample import ENDS, MONTHS, STORES, WINDOWS, observations, shift
from ui import conclusion, render


class ImportTests(unittest.TestCase):
    def test_repeatable_complete_panel(self):
        sample = synth_csv()
        self.assertEqual(sample.getvalue(), synth_csv().getvalue())
        db = build_database(sample)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT count(*) FROM observation").fetchone()[0], 4365)
        with self.assertRaises(sqlite3.OperationalError):
            db.execute("DELETE FROM observation")

    def test_rejects_invalid_keys_and_availability(self):
        for line in (
            "market,Juniper Bay,H01,2024-01,10,reported",
            "market,Juniper Bay,R10,2023-01,10,reported",
            "market,Juniper Bay,R10,2024-01,10,withheld",
            "market,Juniper Bay,R10,2024-01,,reported",
            "market,Juniper Bay,R10,2024-01,-3,reported",
            "market,Juniper Bay,R10,2024-13,100,reported",
            "market,Not here,R10,2024-01,100,reported",
            "demand,Juniper Bay,R10,2024-01,101,reported",
            "shops,Juniper Bay,R10,2024-01,85,reported",
            "shop,S99,,2024-12,10,reported",
            "shop,S01,R10,2024-12,10,reported",
            "shop,S01,,2024-12,10,other",
        ):
            with self.subTest(line=line), self.assertRaises(ValueError):
                normalize(line.split(","))

    def test_zero_is_distinct_from_missing(self):
        for status, raw, expected in [("missing", "", None), ("withheld", "", None), ("reported", "0", 0)]:
            record = normalize(["market", "Juniper Bay", "R10", "2026-02", raw, status])
            self.assertEqual(record[4:6], (expected, status))

    def test_duplicate_missing_and_malformed_rows(self):
        src = synth_csv().getvalue()
        rows = src.splitlines(True)
        for invalid in (src + rows[1], "".join(rows[:-1]), "bad,header\n", rows[0] + "invalid\n"):
            with self.assertRaises(ValueError):
                build_database(io.StringIO(invalid))


class Reports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = build_database()
        cls.addClassCleanup(cls.db.close)

    def test_shift(self):
        self.assertEqual(shift("2024-01", -1), "2023-12")
        self.assertEqual(shift("2023-10", 14), "2024-12")

    def test_change_baseline(self):
        self.assertIsNone(growth(5, 0))
        self.assertIsNone(growth(None, 700))
        self.assertEqual(growth(0, 700), -100)
        self.assertEqual(growth(300, 200), 50)

    def test_default_against_known_totals(self):
        r = report(self.db)
        self.assertEqual(r["totals"], {
            "store_now": 41758088, "store_base": 45515577,
            "market_now": 898867200, "market_base": 874790400,
            "store_pct": -8.26, "market_pct": 2.75, "gap_pp": -11.01,
        })
        self.assertIn("behind", conclusion(r))
        self.assertNotEqual(r["totals"]["store_pct"],
                            round(sum(row["store_pct"] for row in r["rows"]) / 12, 2))

    def test_code_change_and_annual_publication(self):
        r = report(self.db, "S01", "2024-02", 3)
        self.assertEqual([row["code_now"] for row in r["rows"]], ["H01", "R10", "R10"])
        self.assertEqual([row["code_base"] for row in r["rows"]], ["H01"] * 3)
        self.assertEqual(r["establishments"]["period"], "2023-12")
        self.assertEqual(r["demand"]["period"], "2024-02")
        self.assertEqual(r["complete"], 3)

    def test_planted_effects_and_control(self):
        for code, sign in [("S01", -1), ("S02", 1), ("S03", 0)]:
            gap = report(self.db, code, months=6)["totals"]["gap_pp"]
            self.assertEqual((gap > 0) - (gap < 0), sign)

    def test_suppression_blocks_only_affected_totals(self):
        for code, key, state in (("S25", "market_base", "missing"),
                                 ("S54", "market_now", "withheld")):
            r = report(self.db, code)
            self.assertEqual(r["complete"], 11)
            self.assertIsNone(r["totals"][key])
            self.assertIsNone(r["totals"]["gap_pp"])
            self.assertIsNotNone(r["totals"]["store_pct"])
            self.assertIn("incomplete", conclusion(r))
            self.assertEqual(sum(row[key + "_status"] == state for row in r["rows"]), 1)
            self.assertIsNotNone(report(self.db, code, months=3)["totals"]["gap_pp"])
        self.assertIsNone(report(self.db, "S13")["demand"]["value"])
        self.assertIsNone(report(self.db, "S43")["establishments"]["value"])

    def test_export_preserves_hidden_source(self):
        rows = list(csv.DictReader(io.StringIO(export_csv(report(self.db, "S54")))))
        self.assertEqual(rows[8]["market_now"], "")
        self.assertEqual(rows[8]["market_now_status"], "withheld")
        self.assertEqual(rows[8]["gap_pp"], "")
        self.assertEqual(rows[8]["month"], "2026-09")

    def test_independent_panel_reconciliation(self):
        # Direct source scan as an independent check of joins, period offsets and sums.
        ledger = {}
        sector_map = dict(zip(("H01", "B03", "O07", "R10", "R15", "R27"),
                              ("Home goods", "Bookshops", "Outdoor gear") * 2))
        for kind, area, code, ym, value, flag in observations():
            if kind == "shop":
                ledger[area, ym] = value
            elif kind == "market":
                ledger[area, sector_map[code], ym] = value
        for shop in STORES.values():
            for end in ENDS[::9]:
                offset = MONTHS.index(end) + 1
                for span in WINDOWS:
                    r = report(self.db, shop.code, end, span)
                    self.assertEqual(len(r["rows"]), span)
                    for suffix, stop in (("now", offset), ("base", offset - 12)):
                        months = MONTHS[stop-span:stop]
                        sales = [ledger[shop.code, ym] for ym in months]
                        market = [ledger[shop.district, shop.sector, ym] for ym in months]
                        self.assertEqual(r["totals"]["store_" + suffix], sum(sales))
                        self.assertEqual(r["totals"]["market_" + suffix],
                                         None if None in market else sum(market))

    def test_evidence_links_match_periods(self):
        for span in WINDOWS:
            page = render(report(self.db, months=span))
            targets = re.findall(r'href="#(month-[0-9-]+)"', page)
            self.assertEqual(len(targets), span)
            self.assertEqual(set(targets), set(re.findall(r'id="(month-[0-9-]+)"', page)))
            self.assertIn("Synthetic data", page)
            self.assertNotRegex(page, r'(?:src|href)="(?:https?:|//)')

    def test_cli_export(self):
        command = [sys.executable, str(Path(__file__).with_name("app.py")),
                   "export", "--months", "3", "--store", "S03"]
        csv_data = subprocess.check_output(command, text=True)
        rows = list(csv.DictReader(io.StringIO(csv_data)))
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["store_id"] == "S03" for r in rows))


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = Server(0)
        cls.addClassCleanup(server.server_close)
        cls.addr = server.server_address
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(server.shutdown)

    def get(self, path):
        connection = HTTPConnection(*self.addr, timeout=3)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.headers, response.read().decode()
        finally:
            connection.close()

    def test_local_routes(self):
        self.assertEqual(self.addr[0], "127.0.0.1")
        code, _, body = self.get("/api/health")
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)["synthetic"])
        _, headers, body = self.get("/style.css")
        self.assertIn("text/css", headers["Content-Type"])
        self.assertIn(".trend", body)
        self.assertEqual(self.get("/sample.csv")[2], synth_csv().getvalue())

    def test_selection_and_evidence_match(self):
        query = "?store=S25&months=6&end=2025-03"
        code, _, body = self.get("/" + query)
        self.assertEqual(code, 200)
        self.assertIn("Paper Cider", body)
        href = unescape(re.search('href="(/evidence.csv[^"]+)"', body)[1])
        code, headers, csv_body = self.get(href)
        self.assertEqual(code, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        rows = list(csv.DictReader(io.StringIO(csv_body)))
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[-1]["market_now_status"], "missing")
        api = json.loads(self.get("/api/report" + query)[2])
        self.assertEqual(api["complete"], 5)
        self.assertIsNone(api["totals"]["market_pct"])

    def test_unknown_route_and_invalid_selections(self):
        self.assertEqual(self.get("/app.py")[0], 404)
        for bad in ("store=X", "store=", "store=S01&store=S02", "months=-9",
                    "months=13", "end=2023-11", "mystery=2", "store=%3Cscript%3E"):
            with self.subTest(bad=bad):
                self.assertEqual(self.get("/?" + bad)[0], 400)


if __name__ == "__main__":
    unittest.main()
