"""tools/model_quality.py、gemini_pool 的品質排序、keypool 的指紋記帳（0.54.0）。
假資料與預期數字和 AI-Search-Fetch 的 tests/router/modelQuality.test.ts 相同：兩套實作（Python／TypeScript）結果要一致。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gemini_pool as gp  # noqa: E402
import keypool  # noqa: E402
import model_quality as mq  # noqa: E402


def row(name, rating, half=4):
    return {"name": name, "lower": rating - half, "date": "2026-11-22"}


FACT = [row("Gemini 4 Hydrogen (High)", 1494, 8), row("Gemini 3.5 Flash (High)", 1478, 3), row("Gemini 3.5 Flash (Medium)", 1467, 3),
        row("Gemini 3.8 Flash (High)", 1469, 3), row("Gemini 3.5 Flash-Lite", 1447), row("Gemma 4 31B", 1449, 7), row("Qwen3.8-27B", 1437),
        row("Gemini 3.1 Flash-Lite Preview", 1433), row("gpt-oss-120b", 1385, 7), row("Llama 3.1 8B Instruct", 1300)]
TEXT = [row("gpt-oss-120b", 1365), row("gpt-oss-20b", 1288, 6), row("Gemini 3.5 Flash-Lite", 1427), row("Llama 3.1 8B Instruct", 1187)]
VISION = [row("Gemini 3.8 Flash (High)", 1312), row("Gemini 3.5 Flash-Lite", 1265)]


def quality_with(table):
    q = mq.Quality(home=Path(tempfile.mkdtemp()), get=lambda url: (_ for _ in ()).throw(OSError("offline")), log=lambda s: None)
    q.data = table
    return q


class Names(unittest.TestCase):
    def test_ids_match_leaderboard(self):
        self.assertEqual(mq.norm_model("Gemini 3.5 Flash-Lite"), "gemini-3.5-flash-lite")
        self.assertEqual(mq.norm_model("Gemini 4 Hydrogen (High)"), "gemini-4-hydrogen")
        self.assertEqual(mq.norm_model("openai/gpt-oss-120b"), "gpt-oss-120b")
        self.assertEqual(mq.norm_model("@cf/meta/llama-3.1-8b-instruct-fp8-fast"), "llama-3.1-8b-instruct")
        self.assertEqual(mq.norm_model("qwen/qwen3.8-27b"), "qwen3.8-27b")
        self.assertEqual(mq.norm_model("google/gemma-4-31b-it:free"), "gemma-4-31b")


class Table(unittest.TestCase):
    def setUp(self):
        self.q = quality_with(mq.build(FACT, TEXT, VISION, 0))

    def test_lower_bound_and_best_variant(self):
        self.assertEqual(self.q.of("gemini-4-hydrogen"), 1486)
        self.assertEqual(self.q.of("gemini-3.5-flash"), 1475)
        self.assertEqual(self.q.of("gemini-3.1-flash-lite"), 1429)
        self.assertIsNone(self.q.of("openrouter/free"))

    def test_both_boards_averaged(self):
        self.assertEqual(self.q.of("openai/gpt-oss-120b"), 1379.5)
        fact = [row("Gemini 3.5 Flash (High)", 1478, 3), row("Gemini 3.7 Flash (High)", 1476, 4), row("Gemini 3.6 Flash (High)", 1472, 4), row("Gemini 3.8 Flash (High)", 1469, 3), row("x-anchor", 1400, 0)]
        text = [row("Gemini 3.8 Flash (High)", 1501, 4), row("Gemini 3.7 Flash (High)", 1489, 5), row("Gemini 3.5 Flash (High)", 1483, 4), row("Gemini 3.6 Flash (High)", 1479, 4), row("x-anchor", 1400, 0)]
        q = quality_with(mq.build(fact, text, [], 0))
        self.assertEqual(q.sort(["gemini-3.5-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.8-flash"]),
                         ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.5-flash", "gemini-3.6-flash"])

    def test_text_only_models_calibrated_by_median_offset(self):
        self.assertEqual(self.q.of("openai/gpt-oss-20b"), 1282 + 20)

    def test_vision_falls_back_to_calibrated_text(self):
        self.assertEqual(self.q.of("gemini-3.8-flash", "vision"), 1308)
        self.assertEqual(self.q.of("gemini-4-hydrogen", "vision"), 1316)

    def test_sort_keeps_unscored_ahead_of_next_scored(self):
        self.assertEqual(self.q.sort(["openai/gpt-oss-120b", "openrouter/free", "gemini-3.5-flash-lite", "zzz"]),
                         ["openrouter/free", "gemini-3.5-flash-lite", "openai/gpt-oss-120b", "zzz"])
        self.assertEqual(self.q.sort(["gemini-5-flash", "gemini-4-hydrogen", "gemini-3.5-flash-lite"])[0], "gemini-5-flash")

    def test_gemma_is_last_resort(self):
        self.assertEqual(self.q.sort(["gemma-4-31b-it", "gemini-3.1-flash-lite", "openai/gpt-oss-120b"]),
                         ["gemini-3.1-flash-lite", "openai/gpt-oss-120b", "gemma-4-31b-it"])

    def test_no_table_keeps_order(self):
        self.assertEqual(quality_with({}).sort(["b", "a"]), ["b", "a"])


class Fetching(unittest.TestCase):
    def page(self, n, cfg):
        return {"rows": [{"row": {"model_name": f"{cfg}{i}", "rating": 1400 - i, "rating_lower": 1390 - i, "leaderboard_publish_date": "2026-12-01"}} for i in range(n)], "num_rows_total": n}

    def test_pagination_retry_and_keep_previous_subset(self):
        calls = {"n": 0}

        def get(url):
            calls["n"] += 1
            cfg = url.split("config=")[1].split("&")[0]
            if cfg == "vision":
                raise OSError("timeout")
            if calls["n"] == 1:
                raise OSError("flaky")  # 第一頁第一次失敗 → 重試
            return self.page(12, cfg)

        home = Path(tempfile.mkdtemp())
        q = mq.Quality(home=home, get=get, log=lambda s: None, now=lambda: 100.0)
        q.data = {"vision": {"old-model": 1300.0}}
        q.refresh()
        self.assertGreaterEqual(len(q.data["text"]), 12)
        self.assertEqual(q.data["vision"]["old-model"], 1300.0)  # 這次沒抓到 → 沿用
        self.assertTrue((home / "state" / "model-quality.json").exists())


class PoolOrdering(unittest.TestCase):
    def test_best_and_bulk_sorted_by_quality(self):
        q = quality_with(mq.build(FACT, TEXT, VISION, 0))
        q.table = lambda force=False: q.data
        p = gp.Pool(keys=["K"], home=Path(tempfile.mkdtemp()), log=lambda s: None, http_get=lambda u, h: "{}", quality=q)
        self.assertEqual(p._by_quality(["gemini-3.8-flash", "gemini-3.5-flash", "gemini-4-hydrogen"], "best"),
                         ["gemini-4-hydrogen", "gemini-3.5-flash", "gemini-3.8-flash"])  # 這份假資料只有事實正確性榜
        self.assertEqual(p._by_quality(["gemini-4-hydrogen", "gemini-3.1-flash-lite", "gemini-3.5-flash-lite"], "bulk"),
                         ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-4-hydrogen"])

    def test_tests_never_hit_network(self):
        p = gp.Pool(keys=["K"], home=Path(tempfile.mkdtemp()), log=lambda s: None, http_get=lambda u, h: "{}")
        self.assertIsNone(p.quality)

    def test_retiring_within_30_days_ranked_last(self):
        now = 1_800_000_000.0
        cat = gp.Catalog(Path(tempfile.mkdtemp()), lambda u, h: "", lambda: now, lambda s: None)
        lst = [{"name": n, "in": 0, "out": 0, "methods": ["generateContent"]} for n in ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.1-flash-lite")]
        prices = {"gemini-3.8-flash": {"free": True, "out": 3.75}, "gemini-3.6-flash": {"free": True, "out": 3.75}, "gemini-3.1-flash-lite": {"free": True, "out": 1.5}}
        names = [m["name"] for m in cat.rank(lst, prices, deprecated={"gemini-3.8-flash": now + 5 * 86400, "gemini-3.1-flash-lite": now + 150 * 86400})]
        self.assertEqual(names, ["gemini-3.6-flash", "gemini-3.1-flash-lite", "gemini-3.8-flash"])


class FingerprintLedger(unittest.TestCase):
    def test_spend_fp_and_blocked_all_across_services(self):
        home = Path(tempfile.mkdtemp())
        now = lambda: 1_800_000_000.0  # noqa: E731
        g = keypool.TestBudget("gemini", home, now)
        for _ in range(4):
            g.spend_fp("aaaaaaaaaaaa", "gemini-4-hydrogen")  # 每天 20 次的 20%＝4
        groq = keypool.TestBudget("groq", home, now)
        groq.spend_fp("bbbbbbbbbbbb", "openai/gpt-oss-120b")
        self.assertEqual(groq.cap("openai/gpt-oss-120b"), (200, "day"))
        self.assertEqual(keypool.TestBudget("serpapi", home, now).cap(), (50, "month"))
        self.assertEqual(g.used_fp("aaaaaaaaaaaa", "gemini-4-hydrogen"), 4)
        self.assertEqual(keypool.TestBudget.blocked_all(home, now), ["gemini|aaaaaaaaaaaa|gemini-4-hydrogen"])
        json.loads((home / "state" / "keypool-test.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
