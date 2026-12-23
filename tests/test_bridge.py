"""0.71.8 共用訊息管道（tools/bridge.py、tools/bridge-channel.mjs）。使用者 12/23：「你們的共用溝通地方有傳訊息就要馬上了」
「你不能用沒時效的工具嗎?」「可以用在全專案，不限於這個嗎?」。不連網：權杖與送出都用假的。"""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import bridge  # noqa: E402

KNOWN_CHANNEL_HASH = "b2d2790bc7b2"  # 對應 plugin.json 1.3.0


class Say(unittest.TestCase):
    def test_posts_with_token_and_ascii_from(self):
        seen = {}

        class R:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"id":1,"listeners":1}'

        def fake(req, timeout=0):
            seen.update(url=req.full_url, data=req.data, h={k.lower(): v for k, v in req.header_items()})
            return R()
        with mock.patch.object(bridge, "token", return_value="T0K"), mock.patch.object(bridge.urllib.request, "urlopen", fake):
            self.assertEqual(bridge.say("你好", "duet"), 0)
        self.assertTrue(seen["url"].endswith("/bridge"))
        self.assertEqual(seen["data"], "你好".encode("utf-8"))
        self.assertEqual((seen["h"]["x-bridge-token"], seen["h"]["x-from"], seen["h"]["x-kind"]), ("T0K", "duet", "msg"))

    def test_no_token_no_send(self):
        with mock.patch.object(bridge, "token", return_value=""), mock.patch.object(bridge.urllib.request, "urlopen") as u:
            self.assertEqual(bridge.say("x"), 1)
            u.assert_not_called()

    def test_recent_save_writes_feed(self):
        """0.73.0：recent --save 寫給 hook 讀的最近動態。"""
        import tempfile

        class R:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return '[{"id":1,"text":"你好"}]'.encode("utf-8")
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": d}), \
                mock.patch.object(bridge, "token", return_value="T"), mock.patch.object(bridge.urllib.request, "urlopen", lambda *a, **k: R()):
            self.assertEqual(bridge.main(["recent", "100", "--save"]), 0)
            got = json.loads((Path(d) / "state" / "bridge-recent.json").read_text(encoding="utf-8"))
        self.assertEqual(got, {"rows": [{"id": 1, "text": "你好"}]})

    def test_default_from_is_ascii(self):
        with mock.patch.dict(os.environ, {"BRIDGE_FROM": "", "CLAUDE_CODE_REMOTE": "true"}):
            self.assertEqual(bridge.default_from(), "cloud")


class Channel(unittest.TestCase):
    def test_handshake_declares_channel(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("沒有 node")
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
        env = {**os.environ, "STOCKWEB_SECRETS_REPO": "invalid/none", "GH_TOKEN": "invalid"}
        r = subprocess.run([node, str(REPO / "tools" / "bridge-plugin" / "bridge" / "bridge-channel.mjs")], input="\n".join(map(json.dumps, msgs)) + "\n",
                           capture_output=True, text=True, encoding="utf-8", timeout=60, env=env)
        out = [json.loads(x) for x in r.stdout.splitlines() if x.strip()]
        init = next(o for o in out if o.get("id") == 1)["result"]
        self.assertIn("claude/channel", init["capabilities"]["experimental"])
        self.assertIn("bridge.py say", init["instructions"])
        self.assertEqual(next(o for o in out if o.get("id") == 2)["result"], {"tools": []})


class Plugin(unittest.TestCase):
    def test_plugin_layout(self):
        root = REPO / "tools" / "bridge-plugin"
        mk = json.loads((root / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(mk["name"], "cds-local")
        self.assertEqual([p["name"] for p in mk["plugins"]], ["bridge"])
        self.assertEqual(json.loads((root / "bridge" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["name"], "bridge")
        mcp = json.loads((root / "bridge" / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["bridge"]
        self.assertTrue(mcp["args"][0].endswith("bridge-channel.mjs"))
        self.assertTrue((root / "bridge" / "bridge-channel.mjs").is_file())

    def test_plugin_version_bumped_with_channel(self):
        """改了 bridge-channel.mjs 卻沒提高 plugin.json 版本號，`claude plugin update` 不會更新快取（12/23 實測）。
        記錄目前內容雜湊：雜湊變了就要一起改版本號與這裡的對照。"""
        import hashlib
        root = REPO / "tools" / "bridge-plugin" / "bridge"
        h = hashlib.sha256((root / "bridge-channel.mjs").read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]
        ver = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
        self.assertEqual({"1.3.0": KNOWN_CHANNEL_HASH}.get(ver), h, f"bridge-channel.mjs 改了（{h}）：提高 plugin.json 版本號並更新 KNOWN_CHANNEL_HASH")


if __name__ == "__main__":
    unittest.main()
