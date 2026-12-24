"""tools/websearch.py（0.29.0）：回應解析、限流判斷與換家順序、大結果存檔、安裝器寫的伺服器清單。不連網。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "installer"))
spec = importlib.util.spec_from_file_location("websearch", REPO / "tools" / "websearch.py")
ws = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ws)  # type: ignore[union-attr]

from cds import web  # noqa: E402
from cds.paths import Layout  # noqa: E402


def ok_text(text, is_error=False):
    return {"jsonrpc": "2.0", "id": 2, "result": {"content": [{"type": "text", "text": text}], "isError": is_error}}


class FakeServers:
    """依網址決定每個伺服器的行為：'ok:文字'、'limit'（HTTP 429）、'cap'（200 但內容是額度用完）、'down'（連不上）。"""

    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.calls = []

    def __call__(self, url, body, headers, sid=None, timeout=60):
        if body.get("method") == "initialize":
            return {"jsonrpc": "2.0", "id": 1, "result": {"serverInfo": {"name": url}}}, "sid"
        if body.get("method", "").startswith("notifications/"):
            return None, sid
        self.calls.append((url, body["params"].get("name")))
        b = self.behaviour[url]
        if b == "limit":
            raise ws.LimitError("HTTP 429")
        if b == "down":
            raise ws.CallError("連線失敗")
        if b == "mcap":  # 2026-12-01 實測 tavily keyless 月額度用完的回應
            return ok_text('{"code":"monthly_cap_reached_bonus_eligible","message":"You reached the monthly keyless Tavily limit."}'), sid
        if b == "cap":
            return ok_text('{"code":"daily_cap_reached","message":"You reached the daily keyless Tavily limit."}'), sid
        return ok_text(b[3:]), sid


REG = {n: {"url": n, "headers": {}} for n in ("parallel", "parallel-key", "exa", "exa-key", "tavily", "firecrawl")}


class Chain(unittest.TestCase):
    def run_with(self, behaviour, order=None, kind="search"):
        fake = FakeServers(behaviour)
        saved = ws._post
        ws._post = fake
        self.addCleanup(setattr, ws, "_post", saved)
        logs = []
        build = (lambda s: ws.search_args(s, "q", 3)) if kind == "search" else (lambda s: ws.fetch_args(s, "https://x", None))
        return ws.run_chain(REG, order or ws.SEARCH_ORDER, build, log=logs.append), fake, logs

    def test_free_version_first(self):
        (name, text), fake, _ = self.run_with({"parallel": "ok:A"})
        self.assertEqual((name, text), ("parallel", "A"))
        self.assertEqual(fake.calls, [("parallel", "web_search")])

    def test_limit_switches_to_key_version_same_service(self):
        (name, text), fake, logs = self.run_with({"parallel": "limit", "parallel-key": "ok:K"})
        self.assertEqual(name, "parallel-key")
        self.assertIn("限流", logs[0])

    def test_cap_text_counts_as_limit(self):
        (name, _), fake, _ = self.run_with({"tavily": "cap", "firecrawl": "ok:F"}, order=["tavily", "firecrawl"])
        self.assertEqual(name, "firecrawl")  # tavily 沒有 -key 版就換下一家

    def test_monthly_cap_text_counts_as_limit(self):
        reg = dict(REG, **{"tavily-key": {"url": "tavily-key", "headers": {}}})
        fake = FakeServers({"tavily": "mcap", "tavily-key": "ok:T"})
        saved = ws._post
        ws._post = fake
        self.addCleanup(setattr, ws, "_post", saved)
        name, text = ws.run_chain(reg, ["tavily"], lambda s: ws.search_args(s, "q", 3), log=lambda m: None)
        self.assertEqual((name, text), ("tavily-key", "T"))  # 月額度用完要換金鑰版，不可把錯誤 JSON 當結果

    def test_other_error_skips_to_next_service_not_key(self):
        (name, _), fake, _ = self.run_with({"parallel": "down", "parallel-key": "ok:K", "exa": "ok:E"})
        self.assertEqual(name, "exa")
        self.assertNotIn(("parallel-key", "web_search"), fake.calls)

    def test_all_fail_raises(self):
        with self.assertRaises(ws.CallError):
            self.run_with({"parallel": "limit", "parallel-key": "limit", "exa": "down", "tavily": "cap", "firecrawl": "down"})

    def test_fetch_tool_names(self):
        (_, _), fake, _ = self.run_with({"parallel": "ok:P"}, order=ws.FETCH_ORDER, kind="fetch")
        self.assertEqual(fake.calls, [("parallel", "web_fetch")])
        self.assertEqual(ws.fetch_args("firecrawl", "u", None)[0], "firecrawl_scrape")


class Parsing(unittest.TestCase):
    def test_sse_picks_matching_id(self):
        raw = 'event: message\ndata: {"jsonrpc":"2.0","method":"notify"}\n\nevent: message\ndata: {"jsonrpc":"2.0","id":2,"result":{"x":1}}\n\n'
        self.assertEqual(ws.parse_response(raw, "text/event-stream", 2)["result"], {"x": 1})

    def test_json_and_empty(self):
        self.assertEqual(ws.parse_response('{"id":2,"result":{}}', "application/json", 2)["id"], 2)
        self.assertIsNone(ws.parse_response("", "application/json", 2))

    def test_rate_limit_word_in_long_result_is_not_limit(self):
        body = "1. Rate limits | Gemini API\n" +"Rate limits apply per project, not per API key. " * 40
        self.assertFalse(ws.looks_limited(body, False))  # 正常結果內文提到 rate limit 不算限流（2026-12-08 誤判）
        self.assertTrue(ws.looks_limited("Error: rate limit exceeded, too many requests", False))  # 短的錯誤訊息照算
        self.assertTrue(ws.looks_limited(body, True))  # 伺服器標 isError 照算
        self.assertTrue(ws.looks_limited('{"error":"monthly_cap_reached_bonus_eligible"}' + " x" * 800, False))  # 額度專用字樣長短都算

    def test_is_error_raises_call_error(self):
        saved = ws._post
        ws._post = lambda url, body, h, sid=None, timeout=60: (
            ({"id": 1, "result": {}}, "s") if body.get("method") == "initialize" else (ok_text("bad args", True), "s"))
        self.addCleanup(setattr, ws, "_post", saved)
        with self.assertRaises(ws.CallError):
            ws.call_tool({"url": "u", "headers": {}}, "t", {})


class SaveAndRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cds-ws-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_long_result_saved_and_truncated(self):
        out = []
        p = ws.save_and_print("search", "exa", "字" * 100, 10, home=self.tmp, emit=out.append)
        self.assertEqual(p.read_text(encoding="utf-8"), "字" * 100)
        self.assertIn("只印前 10 字", out[-1])
        self.assertTrue(str(p).startswith(str(self.tmp / "state" / "websearch")))

    def test_installer_registry_roundtrip_and_removal(self):
        lay = Layout(self.tmp)
        want = {"exa": {"url": "https://mcp.exa.ai/mcp", "headers": {}},
                "exa-key": {"url": "https://mcp.exa.ai/mcp", "headers": {"x-api-key": "SECRET"}}}
        web.write_registry(lay, want)
        self.assertEqual(ws.load_registry(self.tmp), want)
        self.assertEqual(ws.registry_path(self.tmp), web.registry_path(lay))  # 兩邊路徑同一個
        web.write_registry(lay, {})
        self.assertEqual(ws.load_registry(self.tmp), {})

    def test_main_without_registry_exits_2(self):
        import os
        saved = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.addCleanup(lambda: os.environ.__setitem__("CLAUDE_CONFIG_DIR", saved) if saved else os.environ.pop("CLAUDE_CONFIG_DIR", None))
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(ws.main(["search", "x"]), 2)
        self.assertIn("install.py web", buf.getvalue())


class JinaReader(unittest.TestCase):
    """jina（Jina Reader）不是 MCP：POST 網址、回 Markdown。下面的回應是 2026-12-24 免金鑰實測的真實格式（正文縮短）。"""
    OK = "Title: Example Domain\n\nURL Source: https://example.com/\n\nMarkdown Content:\n# 標題\n\n內文\n"
    TARGET_403 = ("Title: Just a moment...\n\nURL Source: https://www.dcard.tw/f\n\nWarning: Target URL returned error 403: Forbidden\n"
                  "Warning: This page maybe requiring CAPTCHA, please make sure you are authorized to access this page.\n\nMarkdown Content:\n## 正在執行安全驗證\n")
    SPEC = {"url": "https://r.jina.ai/", "headers": {"x-no-cache": "true"}, "kind": "reader"}

    def serve(self, status=200, body=OK):
        """真的開一個本機 HTTP 伺服器，連標頭、POST 內文、狀態碼都實際走一遍。"""
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        seen = []

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(body.encode("utf-8"))

            def log_message(self, *_a):
                pass
        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return {**self.SPEC, "url": f"http://127.0.0.1:{srv.server_port}/"}, seen

    def fetch(self, spec, url="https://x", others=None):
        saved = ws._post
        ws._post = FakeServers(others or {})
        self.addCleanup(setattr, ws, "_post", saved)
        reg = {**{n: {"url": n, "headers": {}} for n in (others or {})}, "jina": spec}
        return ws.run_chain(reg, ws.FETCH_ORDER, lambda s: ws.fetch_args(s, url, None), log=lambda *_: None)

    def test_url_with_query_hash_and_chinese_goes_in_the_body(self):
        spec, seen = self.serve()
        url = "https://zh.wikipedia.org/wiki/臺北市?action=view#地理"
        self.assertEqual(self.fetch(spec, url), ("jina", self.OK))
        headers, body = seen[0]
        self.assertEqual(body, {"url": url})
        self.assertEqual({k.lower(): v for k, v in headers.items()}["x-no-cache"], "true")

    def test_used_after_mcp_services_and_before_firecrawl(self):
        spec, seen = self.serve()
        self.assertEqual(self.fetch(spec, others={"parallel": "ok:P", "firecrawl": "ok:F"})[0], "parallel")
        self.assertEqual(seen, [], "前面的服務讀得到就不用 jina")
        self.assertEqual(self.fetch(spec, others={"parallel": "down", "exa": "limit", "firecrawl": "ok:F"})[0], "jina")
        self.assertNotIn("jina", ws.SEARCH_ORDER)

    def test_target_error_inside_200_moves_on(self):
        spec, _ = self.serve(body=self.TARGET_403)
        self.assertEqual(self.fetch(spec, others={"firecrawl": "ok:F"}), ("firecrawl", "F"))
        with self.assertRaisesRegex(ws.CallError, "目標網站回 403"):
            self.fetch(spec)

    def test_rate_limit_and_other_http_errors_move_on(self):
        for status in (429, 403, 422):  # 429＝超過每分鐘 20 次；403＝Jina 不讀的網域；422＝網址解析不到
            with self.subTest(status=status):
                spec, _ = self.serve(status, '{"code":%d}' % status)
                self.assertEqual(self.fetch(spec, others={"firecrawl": "ok:F"})[0], "firecrawl")

    def test_empty_page_is_a_failure_but_the_words_in_the_article_are_not(self):
        with self.assertRaises(ws.CallError):
            ws.reader_text("Title: x\n\nURL Source: u\n\nMarkdown Content:\n\n")
        article = self.OK + "Warning: Target URL returned error 403: Forbidden\n"
        self.assertEqual(ws.reader_text(article), article)

    def test_call_and_tools_explain_the_only_tool(self):
        with self.assertRaisesRegex(ws.CallError, "read_url"):
            ws.call_tool(self.SPEC, "search", {})
        saved = ws.load_registry
        ws.load_registry = lambda: {"jina": self.SPEC}
        self.addCleanup(setattr, ws, "load_registry", saved)
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(ws.main(["tools", "jina"]), 0)
        self.assertIn("read_url", buf.getvalue())


if __name__ == "__main__":
    unittest.main()


class Readability(unittest.TestCase):
    """0.30.1：長結果不可讓重要資訊被截掉——搜尋每筆都列、抓頁取出正文、--grep 找原句、截斷時列出後面的標題。"""

    def test_compact_search_lists_every_result(self):
        raw = json.dumps({"results": [{"url": f"https://e/{i}", "title": f"T{i}", "excerpts": ["x" * 3000]} for i in range(10)]})
        out = ws.compact_search(raw, item_chars=100)
        for i in range(10):
            self.assertIn(f"https://e/{i}", out)
        self.assertLess(len(out), 3000)
        self.assertIn("可用 --grep 找", out)

    def test_compact_search_firecrawl_and_tavily_shapes(self):
        fc = json.dumps({"success": True, "data": {"web": [{"url": "u1", "title": "A", "description": "d1"}]}})
        tv = json.dumps({"answer": "ANS", "results": [{"url": "u2", "title": "B", "content": "c2"}]})
        self.assertIn("d1", ws.compact_search(fc))
        self.assertIn("ANS", ws.compact_search(tv))
        self.assertIsNone(ws.compact_search("Title: plain exa text"))

    def test_readable_unwraps_escaped_markdown(self):
        raw = json.dumps({"markdown": "# H1\n\nline A\n\n## H2\n\nPEP 779 here"})
        plain = ws.readable(raw)
        self.assertGreater(len(plain.splitlines()), 4)
        hits = ws.grep_lines(plain, "pep 779")
        self.assertTrue(any("PEP 779 here" in h for h in hits))

    def test_save_truncates_with_outline_and_grep_mode(self):
        tmp = Path(tempfile.mkdtemp(prefix="cds-ws-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        text = json.dumps({"markdown": "intro\n" + "a" * 50 + "\n## Later Section\nSECRET FACT"})
        out = []
        p = ws.save_and_print("fetch", "firecrawl", text, 20, home=tmp, emit=out.append)
        self.assertIn("## Later Section", out[-1])
        self.assertIn("--grep", out[-1])
        self.assertTrue(p.with_suffix(".raw.json").exists())
        self.assertIn("SECRET FACT", p.read_text(encoding="utf-8"))
        out = []
        ws.save_and_print("fetch", "firecrawl", text, 20, home=tmp, emit=out.append, grep="secret")
        self.assertTrue(any("SECRET FACT" in x for x in out))


class CallFallback(unittest.TestCase):
    """0.31.1：call 也免費優先，限流時換同家 -key；非限流錯誤不換；指定 -key 只用它。"""

    def run_call(self, behaviour, name="context7"):
        fake = FakeServers(behaviour)
        saved = ws._post
        ws._post = fake
        self.addCleanup(setattr, ws, "_post", saved)
        reg = {n: {"url": n, "headers": {}} for n in ("context7", "context7-key", "deepwiki")}
        return ws.call_with_fallback(reg, name, "query-docs", {}, log=lambda *_: None), fake

    def test_limit_switches_to_key(self):
        (name, text), _ = self.run_call({"context7": "limit", "context7-key": "ok:K"})
        self.assertEqual((name, text), ("context7-key", "K"))

    def test_free_ok_stays_free(self):
        (name, _), fake = self.run_call({"context7": "ok:F"})
        self.assertEqual(name, "context7")
        self.assertEqual(len(fake.calls), 1)

    def test_other_error_not_switched(self):
        with self.assertRaises(ws.CallError):
            self.run_call({"context7": "down", "context7-key": "ok:K"})

    def test_no_key_version_reraises(self):
        with self.assertRaises(ws.LimitError):
            self.run_call({"deepwiki": "limit"}, name="deepwiki")
