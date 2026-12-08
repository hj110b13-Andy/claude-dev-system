"""0.48.0 多把金鑰輪替與 Gemini 模型排序。

使用者 2026-12-08：「我想要把視窗設定的各金鑰可以填不只一個……當有免金鑰可用還是優先使用，再換金鑰版，金鑰版也不能用再看看有沒有
其他相同的但不同金鑰可用，直到都沒有才用其他替代金鑰」「gemini 都優先使用適合使用且免費版能用的最高等模型，若額度用完不能用就直接換
試下一把金鑰，直到每把金鑰的最高等模型都用完再用下一等模型」「要用成會去看當下的實際狀況」。
"""
from __future__ import annotations

import datetime as dt
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "installer"))

import gemini_pool as gp  # noqa: E402
import keypool  # noqa: E402
import websearch  # noqa: E402
from cds import web  # noqa: E402

# 價格頁（Markdoc 原始碼轉文字後）的最小樣本：格式照 2026-12-08 aistudio.google.com/docs/pricing
PRICING_SAMPLE = """
## Gemini 4 Carbon {% id="gemini-4-carbon" %}
 *[`gemini-4-carbon`](/docs/models/gemini-4-carbon)*
 * Feature
 * Free Tier
 * Paid Tier, per 1M tokens in USD
 ---
 * Input price
 * Not available
 * $4.00
 ---
 * Output price (including thinking tokens)
 * Not available
 * $20.00
## Gemini 4 Hydrogen {% id="gemini-4-hydrogen" %}
 *[`gemini-4-hydrogen`](/docs/models/gemini-4-hydrogen)*
 * Input price
 * Free of charge
 * $1.50
 ---
 * Output price (including thinking tokens)
 * Free of charge
 * $7.50
## Gemini 3.8 Flash {% id="gemini-3.8-flash" %}
 *[`gemini-3.8-flash`](/docs/models/gemini-3.8-flash)*
 * Input price
 * Free of charge
 * $0.75 through December 31, 2026.
 ---
 * Output price (including thinking tokens)
 * Free of charge
 * $3.75 through December 31, 2026.
{% tab title="Batch" %}
 * Output price (including thinking tokens)
 * Not available
 * $1.00
## Gemini 3.6 Flash {% id="gemini-3.6-flash" %}
 *[`gemini-3.6-flash`](/docs/models/gemini-3.6-flash)*
 * Output price (including thinking tokens)
 * Free of charge
 * $3.75
## Gemini 3.5 Flash-Lite {% id="gemini-3.5-flash-lite" %}
 *[`gemini-3.5-flash-lite`](/docs/models/gemini-3.5-flash-lite)*
 * Output price
 * Free of charge
 * $2.50
## Gemma 4 {% id="gemma-4" %}
 * Output price
 * Free of charge
 * Not available
"""

DEPRECATIONS_SAMPLE = """
 * `gemini-2.5-flash`
 * June 17, 2025
 * December 1, 2026
 * `gemini-3.5-flash-lite`
 ---
 * `gemini-2.5-flash-lite`
 * July 22, 2025
 * No shutdown date announced
 *
"""


def m(name, inp=1_048_576, out=65536, methods=("generateContent", "countTokens")):
    return {"name": name, "in": inp, "out": out, "methods": list(methods)}


MODELS = [m("gemini-4-carbon"), m("gemini-4-hydrogen"), m("gemini-3.8-flash"), m("gemini-3.7-flash"), m("gemini-3.6-flash"),
          m("gemini-3.5-flash-lite"), m("gemini-3.1-flash-lite-preview"), m("gemini-2.5-flash"), m("gemini-flash-latest"),
          m("gemini-3.8-flash-tts"), m("gemma-4-26b-a4b-it", 262144), m("gemma-4-31b-it", 262144),
          m("gemini-embedding-2", methods=("embedContent",))]
NOW = dt.datetime(2026, 12, 8, 2, 0, tzinfo=dt.timezone.utc).timestamp()


class KeyList(unittest.TestCase):
    def test_same_rule_in_installer_and_tools(self):
        for v in ["a", " a ", ["a", "b", "a", "", "  "], [], None, 3, ["x", 5, " y"], ""]:
            self.assertEqual(keypool.key_list(v), web.key_list(v), v)
        self.assertEqual(keypool.key_list(["a", " b", "a", ""]), ["a", "b"])

    def test_store_add_del(self):
        local = {"keys": {"gemini": "OLD"}}
        web.set_key_args(local, ["gemini=A", "gemini=B", "exa=E"])
        self.assertEqual(local["keys"], {"gemini": ["A", "B"], "exa": "E"}, "同名多次＝多把；一把存字串（相容舊格式）")
        web.add_key_arg(local, "gemini=C")
        web.add_key_arg(local, "gemini=A")
        self.assertEqual(local["keys"]["gemini"], ["A", "B", "C"], "加一把、重複的不加")
        web.del_key_arg(local, "gemini=2")
        self.assertEqual(local["keys"]["gemini"], ["A", "C"])
        web.del_key_arg(local, "gemini=1")
        self.assertEqual(local["keys"]["gemini"], "C", "剩一把就存回字串")
        web.set_key_args(local, ["gemini="])
        self.assertNotIn("gemini", local["keys"], "值空白＝清除")
        with self.assertRaises(ValueError):
            web.del_key_arg(local, "exa=5")
        self.assertEqual(web.key_summary({"keys": {"gemini": ["a", "b"], "exa": "e", "x": ""}}), "exa, gemini×2")

    def test_mask_hides_every_key(self):
        local = {"keys": {"gemini": ["AAA111", "BBB222"]}}
        self.assertEqual(web.mask("k=AAA111 k2=BBB222", local), "k=*** k2=***")

    def test_load_keys_env_first(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / "claude-dev-system" / "config").mkdir(parents=True)
            (home / "claude-dev-system" / "config" / "local.json").write_text(json.dumps({"keys": {"gemini": ["K1", "K2"]}}), encoding="utf-8")
            self.assertEqual(keypool.load_keys("gemini", home=home), ["K1", "K2"])
            import os
            os.environ["CDS_TEST_KEY"] = "K2"
            try:
                self.assertEqual(keypool.load_keys("gemini", "CDS_TEST_KEY", home=home), ["K2", "K1"], "環境變數排第一、不重複")
            finally:
                del os.environ["CDS_TEST_KEY"]


class PacificMidnight(unittest.TestCase):
    def test_winter_pst(self):
        # 2026-12-08 02:00 UTC＝12-07 18:00 PST → 下一個午夜＝12-08 00:00 PST＝12-08 08:00 UTC
        t = keypool.next_pacific_midnight(NOW)
        self.assertEqual(dt.datetime.fromtimestamp(t, dt.timezone.utc), dt.datetime(2026, 12, 8, 8, 0, tzinfo=dt.timezone.utc))

    def test_summer_pdt(self):
        now = dt.datetime(2026, 7, 1, 20, 0, tzinfo=dt.timezone.utc).timestamp()  # 13:00 PDT
        t = keypool.next_pacific_midnight(now)
        self.assertEqual(dt.datetime.fromtimestamp(t, dt.timezone.utc), dt.datetime(2026, 7, 2, 7, 0, tzinfo=dt.timezone.utc))

    def test_dst_boundaries_2026(self):
        # 2026 夏令時間：3/8 02:00 PST 開始、11/1 02:00 PDT 結束
        self.assertEqual(keypool.pacific_offset(dt.datetime(2026, 3, 8, 9, 59, tzinfo=dt.timezone.utc)), dt.timedelta(hours=-8))
        self.assertEqual(keypool.pacific_offset(dt.datetime(2026, 3, 8, 10, 0, tzinfo=dt.timezone.utc)), dt.timedelta(hours=-7))
        self.assertEqual(keypool.pacific_offset(dt.datetime(2026, 11, 1, 8, 59, tzinfo=dt.timezone.utc)), dt.timedelta(hours=-7))
        self.assertEqual(keypool.pacific_offset(dt.datetime(2026, 11, 1, 9, 0, tzinfo=dt.timezone.utc)), dt.timedelta(hours=-8))


class CooldownStore(unittest.TestCase):
    def test_mark_until_clear_and_no_raw_key(self):
        with tempfile.TemporaryDirectory() as d:
            t = [1000.0]
            cd = keypool.Cooldown("gemini", Path(d), now=lambda: t[0])
            cd.mark("SECRETKEY", "m1", 2000, "當日額度用完")
            self.assertEqual(cd.until("SECRETKEY", "m1"), 2000)
            self.assertEqual(cd.until("SECRETKEY", "m2"), 0)
            self.assertNotIn("SECRETKEY", (Path(d) / "state" / "keypool.json").read_text(encoding="utf-8"), "只存指紋")
            cd.mark("SECRETKEY", "*", 3000, "金鑰無效")
            self.assertEqual(cd.until("SECRETKEY", "m2"), 3000, "整把冷卻涵蓋所有模型")
            cd2 = keypool.Cooldown("gemini", Path(d), now=lambda: t[0])
            self.assertEqual(cd2.until("SECRETKEY", "m1"), 3000, "下次執行讀得到")
            t[0] = 5000
            self.assertEqual(cd2.until("SECRETKEY", "m1"), 0, "過期就能用")
            self.assertEqual(cd2.clear(), 2)


class Pricing(unittest.TestCase):
    def test_parse(self):
        p = gp.parse_pricing(PRICING_SAMPLE)
        self.assertEqual(p["gemini-4-carbon"], {"free": False, "out": 20.0})
        self.assertEqual(p["gemini-4-hydrogen"], {"free": True, "out": 7.5})
        self.assertEqual(p["gemini-3.8-flash"], {"free": True, "out": 3.75}, "只看 Standard 分頁，不被 Batch 價格蓋掉")
        self.assertEqual(p["gemma-4"], {"free": True, "out": None})

    def test_deprecations(self):
        d = gp.parse_deprecations(DEPRECATIONS_SAMPLE)
        self.assertIn("gemini-2.5-flash", d)
        self.assertNotIn("gemini-2.5-flash-lite", d, "沒有停用日的不列")

    def test_page_text_from_html(self):
        html = '<div>## Gemini 4 Hydrogen {% id=&quot;gemini-4-hydrogen&quot; %}</div><script>x</script>'
        self.assertIn('{% id="gemini-4-hydrogen" %}', gp.page_text(html))


class Ranking(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cat = gp.Catalog(Path(self.tmp.name), http=lambda u, h: "", now=lambda: NOW, log=lambda s: None)
        self.prices = gp.parse_pricing(PRICING_SAMPLE)
        self.dep = gp.parse_deprecations(DEPRECATIONS_SAMPLE)

    def tearDown(self):
        self.tmp.cleanup()

    def names(self, **kw):
        return [x["name"] for x in self.cat.rank(MODELS, self.prices, deprecated=self.dep, **kw)]

    def test_best_order(self):
        self.assertEqual(self.names(), ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash",
                                        "gemini-3.5-flash-lite", "gemini-3.1-flash-lite-preview", "gemma-4-31b-it", "gemma-4-26b-a4b-it"])

    def test_excludes(self):
        got = self.names()
        self.assertNotIn("gemini-4-carbon", got, "免費層 Not available 不用")
        self.assertNotIn("gemini-2.5-flash", got, "已過停用日（請求會被轉給別的模型）")
        for n in ("gemini-flash-latest", "gemini-3.8-flash-tts", "gemini-embedding-2"):
            self.assertNotIn(n, got, "別名、語音、嵌入不用")

    def test_estimated_flag(self):
        r = {x["name"]: x for x in self.cat.rank(MODELS, self.prices, deprecated=self.dep)}
        self.assertTrue(r["gemini-3.7-flash"]["est"], "價格頁沒列：比照同家族，標成推估")
        self.assertFalse(r["gemini-3.8-flash"]["est"])

    def test_bulk_lite_first(self):
        got = self.names(profile="bulk")
        self.assertEqual(got[:2], ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite-preview"])
        self.assertEqual(got[2], "gemini-4-hydrogen")

    def test_context_filter(self):
        self.assertNotIn("gemma-4-31b-it", self.names(need_tokens=300_000), "上下文裝不下的不用")

    def test_new_generation_first(self):
        got = [x["name"] for x in self.cat.rank(MODELS + [m("gemini-5-xenon")], self.prices, deprecated=self.dep)]
        self.assertEqual(got[0], "gemini-5-xenon", "價格頁還沒列的新一代先試")

    def test_preview_dropped_when_stable_exists(self):
        got = [x["name"] for x in self.cat.rank([m("gemini-3.1-flash-lite"), m("gemini-3.1-flash-lite-preview")], {}, deprecated={})]
        self.assertEqual(got, ["gemini-3.1-flash-lite"])

    def test_pricing_cache_and_fallback(self):
        calls = []

        def http(u, h):
            calls.append(u)
            raise OSError("離線")
        cat = gp.Catalog(Path(self.tmp.name), http=http, now=lambda: NOW, log=lambda s: None)
        self.assertEqual(cat.pricing(), gp.SNAPSHOT, "抓不到又沒快取：用內建備援")
        n = len(calls)
        cat.pricing(need={"gemini-9-new"})
        self.assertEqual(len(calls), n, "剛試過失敗，一天內不因新模型重抓")


class Classify(unittest.TestCase):
    def test_daily(self):
        body = '{"error":{"code":429,"details":[{"violations":[{"quotaId":"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}'
        scope, until, why = gp.classify(429, body, NOW)
        self.assertEqual((scope, until), ("model", keypool.next_pacific_midnight(NOW)))
        self.assertIn("當日", why)

    def test_minute_with_retry_delay(self):
        body = '{"error":{"details":[{"quotaId":"GenerateRequestsPerMinutePerProjectPerModel-FreeTier"},{"retryDelay":"37s"}]}}'
        scope, until, _ = gp.classify(429, body, NOW)
        self.assertEqual((scope, until), ("model", NOW + 37))

    def test_limit_zero_means_not_free(self):
        scope, until, why = gp.classify(429, "Quota exceeded for metric: generate_content_free_tier_requests, limit: 0, model: gemini-4-carbon", NOW)
        self.assertEqual((scope, until), ("model", NOW + 7 * 86400))
        self.assertIn("免費", why)

    def test_other_codes(self):
        self.assertEqual(gp.classify(503, "overloaded", NOW)[0], "retry")
        self.assertEqual(gp.classify(400, "API key not valid. Please pass a valid API key.", NOW)[0], "key")
        self.assertEqual(gp.classify(404, "not found", NOW)[0], "model")
        self.assertEqual(gp.classify(400, "invalid argument", NOW)[0], "skip")


def http_error(code, body):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(body.encode("utf-8")))


DAILY = '{"error":{"code":429,"message":"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}}'


class Rotation(unittest.TestCase):
    """模型（高→低）在外圈、金鑰在內圈。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.t = [NOW]
        listing = json.dumps({"models": [{"name": "models/" + x["name"], "inputTokenLimit": x["in"], "outputTokenLimit": x["out"],
                                          "supportedGenerationMethods": x["methods"]} for x in MODELS]})

        def get(u, h):
            if "models?" in u:
                return listing
            if "deprecations" in u:
                return DEPRECATIONS_SAMPLE
            return PRICING_SAMPLE * 2  # 至少 5 個模型才算解析成功
        self.get = get
        self.calls: list[tuple[str, str]] = []
        self.sleeps: list[float] = []

    def tearDown(self):
        self.tmp.cleanup()

    def pool(self, keys, behave):
        def post(url, body, headers, timeout):
            model = url.split("/models/")[1].split(":")[0]
            key = headers["x-goog-api-key"]
            self.calls.append((model, key))
            r = behave(model, key)
            if isinstance(r, Exception):
                raise r
            return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "想", "thought": True}, {"text": f"OK {model} {key}"}]}}]}
        return gp.Pool(keys=keys, home=self.home, log=lambda s: None, http_get=self.get, http_post=post,
                       sleep=lambda s: (self.sleeps.append(s), self.t.__setitem__(0, self.t[0] + s)), now=lambda: self.t[0])

    def test_next_key_before_next_model(self):
        def behave(model, key):
            return http_error(429, DAILY) if (model, key) == ("gemini-4-hydrogen", "K1") else None
        text, model, lab = self.pool(["K1", "K2"], behave).generate(gp.text_body("hi"))
        self.assertEqual((model, lab, text), ("gemini-4-hydrogen", "金鑰#2", "OK gemini-4-hydrogen K2"), "思考段不算回答")
        self.assertEqual(self.calls, [("gemini-4-hydrogen", "K1"), ("gemini-4-hydrogen", "K2")])

    def test_all_keys_of_top_model_then_next_model(self):
        def behave(model, key):
            return http_error(429, DAILY) if model == "gemini-4-hydrogen" else None
        _, model, lab = self.pool(["K1", "K2", "K3"], behave).generate(gp.text_body("hi"))
        self.assertEqual((model, lab), ("gemini-3.8-flash", "金鑰#1"))
        self.assertEqual(self.calls[:3], [("gemini-4-hydrogen", k) for k in ("K1", "K2", "K3")])
        # 下一次執行：冷卻紀錄讓它直接從 3.8 Flash 開始，不再撞 Hydrogen
        self.calls.clear()
        self.pool(["K1", "K2", "K3"], behave).generate(gp.text_body("hi"))
        self.assertEqual(self.calls, [("gemini-3.8-flash", "K1")])

    def test_minute_limit_waits_then_retries(self):
        state = {"n": 0}

        def behave(model, key):
            state["n"] += 1
            if state["n"] == 1:
                return http_error(429, '{"error":{"message":"PerMinute","details":[{"retryDelay":"30s"}]}}')
            return None
        # 只有一個模型可選（使用者指定），每分鐘上限 → 等 30 秒再試同一把
        _, model, lab = self.pool(["K1"], behave).generate(gp.text_body("hi"), models=["gemini-4-hydrogen"])
        self.assertEqual((model, lab), ("gemini-4-hydrogen", "金鑰#1"))
        self.assertEqual(self.sleeps, [30.0])

    def test_overload_retries_once_then_next_model(self):
        def behave(model, key):
            return http_error(503, "overloaded") if model == "gemini-4-hydrogen" else None
        p = self.pool(["K1", "K2"], behave)
        _, model, _ = p.generate(gp.text_body("hi"))
        self.assertEqual(model, "gemini-3.8-flash")
        self.assertEqual(self.calls[:3], [("gemini-4-hydrogen", "K1"), ("gemini-4-hydrogen", "K1"), ("gemini-3.8-flash", "K1")],
                         "503 是模型過載不分金鑰：重試一次後換模型，不逐把金鑰撞")

    def test_invalid_key_skipped_for_all_models(self):
        def behave(model, key):
            return http_error(400, "API key not valid") if key == "BAD" else None
        _, model, lab = self.pool(["BAD", "K2"], behave).generate(gp.text_body("hi"))
        self.assertEqual((model, lab), ("gemini-4-hydrogen", "金鑰#2"))
        self.calls.clear()
        self.pool(["BAD", "K2"], behave).generate(gp.text_body("hi"))
        self.assertEqual(self.calls, [("gemini-4-hydrogen", "K2")], "無效金鑰整把冷卻，下次不再試")

    def test_exhausted(self):
        with self.assertRaises(gp.Exhausted):
            self.pool(["K1"], lambda m, k: http_error(429, DAILY)).generate(gp.text_body("hi"))
        with self.assertRaises(gp.Exhausted):
            self.pool([], lambda m, k: None).generate(gp.text_body("hi"))

    def test_output_limit_clamped(self):
        bodies = []

        def post(url, body, headers, timeout):
            bodies.append(body)
            return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "ok"}]}}]}
        p = gp.Pool(keys=["K1"], home=self.home, log=lambda s: None, http_get=self.get, http_post=post, now=lambda: NOW)
        p.generate(gp.text_body("hi", max_output=999999), models=["gemma-4-31b-it"])
        self.assertEqual(bodies[0]["generationConfig"]["maxOutputTokens"], 65536)


class TestBudget20(unittest.TestCase):
    """0.49.0 使用者：「若要測試的話，最多只能用總用量的20%，避免影響到真正要使用的時候」（確認：外部金鑰額度，各服務各金鑰分開算）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        import os
        os.environ[keypool.TEST_ENV] = "1"

    def tearDown(self):
        import os
        os.environ.pop(keypool.TEST_ENV, None)
        self.tmp.cleanup()

    def test_cap_is_20_percent_per_key_and_model(self):
        tb = keypool.TestBudget("gemini", self.home, now=lambda: NOW)
        self.assertEqual(tb.cap("gemini-4-hydrogen"), (4, "day"), "每天 20 次 → 測試 4 次")
        self.assertEqual(tb.cap("gemini-3.5-flash-lite")[0], 100)
        self.assertEqual(tb.cap("gemini-9-unknown"), (1, "day"), "不知道額度：每天 1 次")
        for _ in range(4):
            self.assertTrue(tb.allow("K1", "gemini-4-hydrogen"))
            tb.spend("K1", "gemini-4-hydrogen")
        self.assertFalse(tb.allow("K1", "gemini-4-hydrogen"))
        self.assertTrue(tb.allow("K2", "gemini-4-hydrogen"), "每把金鑰分開算")
        self.assertTrue(tb.allow("K1", "gemini-3.8-flash"), "每個模型分開算")
        later = keypool.TestBudget("gemini", self.home, now=lambda: NOW + 86400)
        self.assertTrue(later.allow("K1", "gemini-4-hydrogen"), "換日（太平洋時間）重算")

    def test_learn_real_quota(self):
        tb = keypool.TestBudget("gemini", self.home, now=lambda: NOW)
        tb.learn("gemini-4-hydrogen", 50)
        self.assertEqual(tb.cap("gemini-4-hydrogen"), (10, "day"))

    def test_pool_skips_key_over_test_budget(self):
        r = Rotation()
        r.setUp()
        r.home = self.home
        try:
            p = r.pool(["K1", "K2"], lambda m, k: None)
            p.budget = keypool.TestBudget("gemini", self.home, now=lambda: NOW)
            for _ in range(4):
                p.budget.spend("K1", "gemini-4-hydrogen")
            _, model, lab = p.generate(gp.text_body("hi"))
            self.assertEqual((model, lab), ("gemini-4-hydrogen", "金鑰#2"), "K1 的 Hydrogen 測試額度用完，換 K2")
        finally:
            r.tearDown()

    def test_websearch_test_mode(self):
        reg = {n: {"n": n} for n in ("exa", "exa-key", "exa-key2")}
        tried = []

        def fake(spec, tool, args):
            tried.append(spec["n"])
            if spec["n"] == "exa":
                raise websearch.LimitError("429")
            return "ok"
        import os
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.home)
        orig = websearch.call_tool
        websearch.call_tool = fake
        try:
            tb = keypool.TestBudget("exa")
            for _ in range(tb.cap()[0]):
                tb.spend("exa-key")
            name, _ = websearch.run_chain(reg, ["exa"], lambda s: ("t", {}), log=lambda s: None)
        finally:
            websearch.call_tool = orig
            del os.environ["CLAUDE_CONFIG_DIR"]
        self.assertEqual((name, tried), ("exa-key2", ["exa", "exa-key2"]), "第 1 把測試額度用完：不呼叫它，直接用第 2 把")


class WebsearchMultiKey(unittest.TestCase):
    SRC = {"mcpServers": {"exa": {"url": "https://e", "default": True, "keyHeader": "x-api-key"},
                          "deepwiki": {"url": "https://d", "default": True}}}

    def test_registry_has_every_key(self):
        local = {"keys": {"exa": ["E1", "E2", "E3"]}}
        reg = web.desired_registry(self.SRC, local)
        self.assertEqual(sorted(reg), ["deepwiki", "exa", "exa-key", "exa-key2", "exa-key3"])
        self.assertEqual(reg["exa-key2"]["headers"]["x-api-key"], "E2")
        self.assertEqual(sorted(web.desired_servers(self.SRC, local)), ["deepwiki", "exa", "exa-key"], "MCP 只帶第一把")
        self.assertEqual(web.desired_servers(self.SRC, local)["exa-key"]["headers"]["x-api-key"], "E1")
        self.assertEqual(sorted(web.desired_registry(self.SRC, {**local, "keyMode": {"exa": "free"}})), ["deepwiki", "exa"])

    def test_chain_tries_every_key_before_next_service(self):
        reg = {"exa": {}, "exa-key": {}, "exa-key2": {}, "exa-key10": {}, "tavily": {}}
        self.assertEqual(websearch.variants(reg, "exa"), ["exa", "exa-key", "exa-key2", "exa-key10"])
        tried = []

        def fake(spec, tool, args):
            name = spec["n"]
            tried.append(name)
            if name in ("exa", "exa-key"):
                raise websearch.LimitError("429")
            return "結果"
        reg = {n: {"n": n} for n in reg}
        orig = websearch.call_tool
        websearch.call_tool = fake
        try:
            name, _ = websearch.run_chain(reg, ["exa", "tavily"], lambda s: ("t", {}), log=lambda s: None)
            self.assertEqual((name, tried), ("exa-key2", ["exa", "exa-key", "exa-key2"]))
            tried.clear()
            name, _ = websearch.call_with_fallback(reg, "exa-key", "t", {}, log=lambda s: None)
            self.assertEqual((name, tried), ("exa-key2", ["exa-key", "exa-key2"]))
        finally:
            websearch.call_tool = orig

    def test_bad_key_does_not_skip_other_keys(self):
        tried = []

        def fake(spec, tool, args):
            tried.append(spec["n"])
            if spec["n"] == "exa":
                raise websearch.LimitError("429")
            if spec["n"] == "exa-key":
                raise websearch.CallError("HTTP 401")
            return "ok"
        reg = {n: {"n": n} for n in ("exa", "exa-key", "exa-key2")}
        orig = websearch.call_tool
        websearch.call_tool = fake
        try:
            name, _ = websearch.run_chain(reg, ["exa"], lambda s: ("t", {}), log=lambda s: None)
        finally:
            websearch.call_tool = orig
        self.assertEqual(name, "exa-key2")


if __name__ == "__main__":
    unittest.main()
