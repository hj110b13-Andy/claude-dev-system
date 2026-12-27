"""雲端開新對話沒掛 secrets 時，【其他 Claude 現況（hook）】帶不進來（12/27 雲端實測：第一則訊息「沒有」）。
真的跑開工腳本、bridge.py 和 hook；只有 gh 和對外連線是假的。"""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_cloud_setup import SCRIPT, _working_bash  # noqa: E402
from test_hooks_audit import HookCase  # noqa: E402

NEWS = "【其他 Claude 現況（hook）】"
GH = """#!/bin/sh
[ -e "{d}/attached" ] || {{ echo "HTTP 403" >&2; exit 1; }}
case "$*" in
  *bridge.env*) echo BRIDGE_TOKEN=T0K ;;
  *local.json*) echo '{{"keys": {{}}}}' ;;
  *) exit 1 ;;
esac
"""
# 真的 bridge.py，只把連線換成假的：權杖對才回最近動態
BRIDGE = """import io, json, os, sys, urllib.error
sys.path.insert(0, {tools!r})
import bridge
def fake(req, timeout=0):
    open({d!r} + "/calls", "a").write("x")
    if os.path.exists({d!r} + "/down") or req.get_header("X-bridge-token") != "T0K":
        raise urllib.error.URLError("down")
    return io.BytesIO(open({d!r} + "/rows.json", "rb").read())
bridge.urllib.request.urlopen = fake
sys.exit(bridge.main())
"""


@unittest.skipIf(os.name == "nt", "雲端是 Linux；Windows 的 subprocess 找不到 sh 寫的假 gh")
class LateSecrets(HookCase):
    def setUp(self):
        super().setUp()
        self.bash = _working_bash()
        if not self.bash:
            self.skipTest("沒有能跑的 bash")
        d = self.d = self.tmp / "bin"
        d.mkdir()
        (d / "gh").write_text(GH.format(d=d), encoding="utf-8")
        (d / "curl").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        for f in ("gh", "curl"):
            (d / f).chmod(0o755)
        now = int(time.time() * 1000)
        self.rows([{"id": now - 5000, "from": "pc", "kind": "status", "text": "bridge-home#aaaa 開始：量 token"}])
        cds = self.home / "claude-dev-system"
        (cds / "tools").mkdir()
        (cds / "tools" / "bridge.py").write_text(BRIDGE.format(tools=str(ROOT / "tools"), d=str(d)), encoding="utf-8")
        (cds / "manifest.json").write_text("{}", encoding="utf-8")
        p = mock.patch.dict(os.environ, {"PATH": f"{d}{os.pathsep}{os.environ['PATH']}", "CLAUDE_CODE_REMOTE": "true", "CDS_CLOUD_AUTOUPDATE": "0",
                                         "CDS_SRC": str(self.tmp / "none"), "CDS_PY": sys.executable})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("CDS_HOOK_TEST", None)
        self.ug.bridge_status = lambda *a: False  # 不送自己的狀態

    def rows(self, rows):
        (self.d / "rows.json").write_text(json.dumps(rows), encoding="utf-8")

    def hook(self, event, **kw):
        self.ug.T0 = time.time()
        return self.ctx(self.run_main({"hook_event_name": event, "session_id": "mine", "cwd": str(self.proj), "prompt": "好", "tool_name": "Bash", **kw}))

    def start(self):
        r = subprocess.run([self.bash, str(SCRIPT), "start"], capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("T0K", r.stdout + r.stderr + (self.home / "cds-cloud.log").read_text(encoding="utf-8"), "權杖不可印出")
        return r.stdout

    def test_status_arrives_in_the_same_turn_after_secrets_are_attached(self):
        self.assertIn("【雲端金鑰（hook）】", self.start())
        self.assertNotIn(NEWS, self.hook("UserPromptSubmit"), "還沒掛 secrets：帶不進來（重現 12/27）")
        self.assertNotIn(NEWS, self.hook("PostToolUse"))
        (self.d / "attached").touch()
        self.assertNotIn(NEWS, self.start(), "腳本只存檔，由 hook 帶，不重複兩份")
        self.assertNotIn(NEWS, self.hook("PostToolUse", agent_id="a1"), "agent 不帶")
        got = self.hook("PostToolUse")
        self.assertIn(NEWS, got)
        self.assertIn("bridge-home#aaaa 正在做：量 token", got)
        self.assertNotIn(NEWS, self.hook("PostToolUse"), "一場只補一次")
        self.assertNotIn(NEWS, self.hook("UserPromptSubmit"), "看過的不重複")

    def test_secrets_attached_from_the_start(self):
        (self.d / "attached").touch()
        self.start()
        self.assertIn(NEWS, self.hook("UserPromptSubmit"), "第一則訊息就有")
        self.assertEqual((self.d / "calls").read_text(), "x", "開工腳本抓過，hook 不再抓一次")

    def test_relay_down_when_start_runs_again(self):
        self.hook("UserPromptSubmit")
        for f in ("attached", "down"):
            (self.d / f).touch()
        self.start()
        (self.d / "down").unlink()
        self.assertIn(NEWS, self.hook("UserPromptSubmit"), "腳本抓不到就清掉 5 分鐘不重試的記號，下一則訊息馬上再試")

    def test_switched_off(self):
        (self.d / "attached").touch()
        with mock.patch.dict(os.environ, {"CDS_BRIDGE_STATUS": "0"}):
            self.start()
            self.assertNotIn(NEWS, self.hook("PostToolUse"))
        self.assertFalse((self.d / "calls").exists())

    def test_not_on_the_pc(self):
        (self.d / "attached").touch()
        self.start()
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": ""}):
            self.assertNotIn(NEWS, self.hook("PostToolUse"), "電腦照舊只在使用者傳訊息時帶")


if __name__ == "__main__":
    unittest.main()
