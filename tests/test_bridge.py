"""0.71.8 共用訊息管道（tools/bridge.py、tools/bridge-channel.mjs）。使用者 12/23：「你們的共用溝通地方有傳訊息就要馬上了」
「你不能用沒時效的工具嗎?」「可以用在全專案，不限於這個嗎?」。不連網：權杖與送出都用假的。"""
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import bridge  # noqa: E402

KNOWN_CHANNEL_HASH = "0ab91c7f4a02"  # 對應 plugin.json 1.4.0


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
        with mock.patch.dict(os.environ, {"CLAUDE_PID": ""}), mock.patch.object(bridge, "token", return_value="T0K"), mock.patch.object(bridge.urllib.request, "urlopen", fake):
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


class FakeRelay:
    """本機假的共用訊息伺服器：只做 /bridge/ws 握手與推訊息、/bridge/recent。"""

    def __init__(self):
        import socket
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.host = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        self.rows, self.ws, self.silent = [], [], False
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.handle, args=(c,), daemon=True).start()

    def handle(self, c):
        import base64
        import hashlib
        req = b""
        while b"\r\n\r\n" not in req:
            got = c.recv(4096)
            if not got:
                return
            req += got
        head = req.decode()
        if "/bridge/recent" in head:
            body = json.dumps(self.rows).encode()
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
            c.close()
            return
        key = re.search(r"(?i)sec-websocket-key: (\S+)", head)[1]
        acc = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        c.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n".encode())
        since = int(re.search(r"since=(\d+)", head)[1])
        self.push(c, {"event": "open", "last": max([r["id"] for r in self.rows] or [1])})
        self.ws.append((c, since, re.search(r"token=(\w*)", head)[1]))
        for r in self.rows:
            if since and r["id"] > since:
                self.push(c, r)

    @staticmethod
    def push(c, obj):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        c.sendall(bytes([0x81]) + (bytes([len(b)]) if len(b) < 126 else bytes([126]) + len(b).to_bytes(2, "big")) + b)

    def say(self, mid, text, silent=False):
        row = {"id": mid, "from": "duet", "time": "t", "kind": "msg", "text": text}
        self.rows.append(row)
        if not silent:
            self.push(self.ws[-1][0], row)


@unittest.skipIf(os.name == "nt" or not shutil.which("node"), "要 node 與假的 gh 指令（Windows 不能直接執行腳本）")
class Reconnect(unittest.TestCase):
    """0.74.0：12/24 08:05 開機時網路還沒通，外掛讀不到權杖就整天沒連上，Duet 08:40、08:53 的訊息都沒送進來。"""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        gh = d / "gh"
        gh.write_text(f'#!/bin/sh\nif [ ! -e {d}/net ]; then touch {d}/net; echo "no network" >&2; exit 1; fi\necho BRIDGE_TOKEN=T0K\n', encoding="utf-8")
        gh.chmod(0o755)
        self.relay = FakeRelay()
        self.addCleanup(self.relay.sock.close)
        self.state = d / "state"
        env = {**os.environ, "PATH": f"{d}{os.pathsep}{os.environ['PATH']}", "MIS_RELAY_HOST": self.relay.host, "CLAUDE_CONFIG_DIR": str(d), "CLAUDE_PID": "4242", "BRIDGE_FEED_MS": "1000"}
        self.p = subprocess.Popen([shutil.which("node"), str(REPO / "tools" / "bridge-plugin" / "bridge" / "bridge-channel.mjs")],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env=env)
        self.addCleanup(self.stop)
        self.out = queue.Queue()
        threading.Thread(target=lambda: [self.out.put(json.loads(x)) for x in self.p.stdout], daemon=True).start()

    def stop(self):
        self.p.stdin.close()
        self.p.wait(10)
        self.p.stdout.close()
        for c, *_ in self.relay.ws:
            c.close()

    def until(self, cond, sec=15):
        end = time.time() + sec
        while not cond():
            self.assertLess(time.time(), end, "等不到")
            time.sleep(0.05)

    def test_retries_token_answers_meanwhile_and_recovers_a_dead_connection(self):
        self.p.stdin.write('{"jsonrpc":"2.0","id":1,"method":"ping"}\n')
        self.p.stdin.flush()
        self.assertEqual(self.out.get(timeout=10)["id"], 1)
        self.until(lambda: self.relay.ws)
        self.assertTrue((Path(self.tmp.name) / "net").exists(), "第一次讀不到")
        self.assertEqual(self.relay.ws[0][2], "T0K")
        self.until((self.state / "bridge-channel-last-id.txt").exists)
        self.state.joinpath("bridge-said").mkdir()
        self.state.joinpath("bridge-said", "10").write_text("4242", encoding="utf-8")
        self.state.joinpath("bridge-said", "11").write_text("999", encoding="utf-8")
        self.relay.say(10, "自己說的")
        self.relay.say(11, "別場對話說的")
        self.assertEqual(self.out.get(timeout=10)["params"]["meta"]["id"], "11")
        self.relay.say(12, "睡眠後漏掉的", silent=True)  # 連線沒關、也沒送來
        self.assertEqual(self.out.get(timeout=10)["params"]["content"], "睡眠後漏掉的")
        self.assertEqual((len(self.relay.ws), self.relay.ws[1][1]), (2, 11), "只重連一次，從上次那則接著補")
        time.sleep(2.5)
        self.assertTrue(self.out.empty(), "不重複送")
        self.assertEqual(len(self.relay.ws), 2)

    def test_say_remembers_who_sent_it(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmp.name, "CLAUDE_PID": "77"}):
            bridge.mark_said('{"id":123,"listeners":1}')
            bridge.mark_said("壞掉的回應")
            self.assertEqual(Path(bridge.said_dir(), "123").read_text(encoding="utf-8"), "77")
            os.utime(Path(bridge.said_dir(), "123"), (1, 1))
            bridge.mark_said('{"id":124}')
            self.assertEqual(os.listdir(bridge.said_dir()), ["124"])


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
        self.assertEqual({"1.4.0": KNOWN_CHANNEL_HASH}.get(ver), h, f"bridge-channel.mjs 改了（{h}）：提高 plugin.json 版本號並更新 KNOWN_CHANNEL_HASH")


if __name__ == "__main__":
    unittest.main()
