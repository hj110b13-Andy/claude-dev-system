"""0.62.0 雲端開機腳本與自動打 tag 流程的靜態檢查（使用者 2026-12-22：「好，剩下三件和併主線都做完」）。"""
from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "installer" / "cloud" / "cds-cloud-setup.sh"
AUTOTAG = REPO / ".github" / "workflows" / "auto-tag.yml"


def _working_bash():
    """找真的能執行的 bash：Git Bash 優先；PATH 上的 bash 要實際跑得起來才算。"""
    for cand in (r"C:\Program Files\Git\bin\bash.exe", shutil.which("bash")):
        if not cand or not Path(cand).exists():
            continue
        try:
            if subprocess.run([cand, "-c", "exit 0"], capture_output=True, timeout=20).returncode == 0:
                return cand
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None


class CloudSetupScript(unittest.TestCase):
    def setUp(self):
        self.s = SCRIPT.read_text(encoding="utf-8")

    def test_downloads_from_main(self):
        self.assertIn("/main/installer/cloud/cds-cloud-setup.sh", self.s, "開工 hook 要從 main 下載自己，不可留草稿分支")
        self.assertNotIn("cloud-setup-draft", self.s)

    def test_always_exit_zero(self):
        self.assertEqual(self.s.rstrip().splitlines()[-1], "exit 0", "官方：setup script 非 0 會讓對話開不起來")

    def test_start_refreshes_self(self):
        """0.71.6：start 更新後要換掉自己並用新版重跑（12/23 雲端實測舊腳本沒有 need_ssh_keygen）。"""
        self.assertIn('refresh_self && exec bash "$CH/cds-cloud-setup.sh" start', self.s)
        self.assertIn("need_ssh_keygen", self.s.split("\ndo_apply() {")[1].split("\n}\n")[0])

    def test_lf_only(self):
        self.assertNotIn(b"\r\n", SCRIPT.read_bytes(), "Linux 執行，不可有 CRLF")

    def test_features(self):
        for needle in ("/usr/local/bin/py", "dispatch-config.json", "register_start", "PIP_BREAK_SYSTEM_PACKAGES=1",
                       "statusline_usage.py", "【雲端金鑰（hook）】", "CDS_ENABLED", "CDS_GATE", "CDS_HOOKS", "CDS_WEB", "CDS_VIDEO", "CDS_DEVTOOLS"):
            self.assertIn(needle, self.s)

    def test_bash_syntax(self):
        bash = _working_bash()
        if not bash:
            self.skipTest("沒有能跑的 bash（Windows 的 System32\\bash.exe 是沒裝發行版的 WSL 殼）")
        r = subprocess.run([bash, "-n", str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_start_replaces_self_and_reruns_once(self):
        """0.71.6 實跑：原始碼那份比已裝的新 → start 換掉自己、用新版重跑一次就停（不連網：假的 curl／gh 一律失敗）。
        使用者 12/23：「你能做的都開始做啊」——雲端要等下次改版才測得到，先在本機實跑。"""
        bash = _working_bash()
        if not bash:
            self.skipTest("沒有能跑的 bash")
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            ch, src, fake = t / "ch", t / "src" / "installer" / "cloud", t / "bin"
            (ch / "claude-dev-system" / "config").mkdir(parents=True)
            src.mkdir(parents=True)
            fake.mkdir()
            for tool in ("curl", "gh"):
                (fake / tool).write_bytes(b"#!/bin/sh\nexit 1\n")
            (ch / "claude-dev-system" / "manifest.json").write_text("{}", encoding="utf-8")
            (ch / "cds-cloud-setup.sh").write_bytes(SCRIPT.read_bytes())
            (src / "cds-cloud-setup.sh").write_bytes(SCRIPT.read_bytes().replace(b"\non() {", b"\n# NEW-MARKER\non() {", 1))
            def pos(p):  # Git Bash 的 PATH 用冒號分隔，C:/… 會被拆開 → 換成 /c/…
                s = str(p).replace("\\", "/")
                return f"/{s[0].lower()}{s[2:]}" if len(s) > 1 and s[1] == ":" else s
            (ch / "claude-dev-system" / "config" / "VERSION").write_text((REPO / "config" / "VERSION").read_text(encoding="utf-8"), encoding="utf-8")
            cmd = (f'chmod +x "{pos(fake)}"/*; export PATH="{pos(fake)}:$PATH" CLAUDE_CONFIG_DIR="{pos(ch)}" '
                   f'CDS_SRC="{pos(t / "src")}" CDS_PY=true; bash "{pos(ch)}/cds-cloud-setup.sh" start')
            r = subprocess.run([bash, "-c", cmd], capture_output=True, text=True, encoding="utf-8", timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(b"NEW-MARKER", (ch / "cds-cloud-setup.sh").read_bytes())
            log = (ch / "cds-cloud.log").read_text(encoding="utf-8")
            self.assertEqual(log.count("開機腳本已換成新版"), 1, log)
            self.assertIn("開關已套用", log)
            self.assertIn("查不到最新版本", log, "假的 curl 要生效，不可連網")


class StatuslineUsage(unittest.TestCase):
    """雲端讀不到登入憑證 → 狀態列的 rate_limits 寫進 usage.json，usage_guard 照讀（官方狀態列文件 Available data）。"""

    def test_writes_usage_and_hook_reads_it(self):
        import json, os, sys, tempfile, time, importlib.util
        with tempfile.TemporaryDirectory() as home:
            future = int(time.time()) + 3600
            payload = {"model": {"display_name": "Opus"},
                       "rate_limits": {"five_hour": {"used_percentage": 92.4, "resets_at": future},
                                       "seven_day": {"used_percentage": 40, "resets_at": future + 86400}}}
            env = dict(os.environ, CLAUDE_CONFIG_DIR=home)
            r = subprocess.run([sys.executable, str(REPO / "tools" / "statusline_usage.py")], input=json.dumps(payload),
                               capture_output=True, text=True, env=env, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("5h 92%", r.stdout)
            st = json.loads((Path(home) / "state" / "usage.json").read_text(encoding="utf-8"))
            self.assertEqual(st["five_hour_pct"], 92.4)
            self.assertEqual(st["source"], "statusline")
            seen = json.loads((Path(home) / "state" / "statusline-seen.json").read_text(encoding="utf-8"))
            self.assertTrue(seen["has_rate_limits"])
            self.assertEqual(seen["windows"], ["five_hour", "seven_day"])
            spec = importlib.util.spec_from_file_location("ug_sl", REPO / "hooks" / "usage_guard.py")
            ug = importlib.util.module_from_spec(spec); spec.loader.exec_module(ug)
            st["fetch_failed_at"] = st["fetched_at"]  # 之後 hook 打端點失敗也照樣用這份數字（重置時間還沒到）
            self.assertEqual(ug.current_pct(st, "five_hour_pct", "five_hour_resets_at"), 92.4)

    def test_no_rate_limits_keeps_state(self):
        import json, os, sys, tempfile
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "state").mkdir()
            (Path(home) / "state" / "usage.json").write_text(json.dumps({"five_hour_pct": 10.0}), encoding="utf-8")
            env = dict(os.environ, CLAUDE_CONFIG_DIR=home)
            r = subprocess.run([sys.executable, str(REPO / "tools" / "statusline_usage.py")], input="{}",
                               capture_output=True, text=True, env=env, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads((Path(home) / "state" / "usage.json").read_text(encoding="utf-8")), {"five_hour_pct": 10.0})


class AutoTagWorkflow(unittest.TestCase):
    def test_tags_and_dispatches(self):
        w = AUTOTAG.read_text(encoding="utf-8")
        self.assertIn("config/VERSION", w)
        self.assertIn("gh workflow run release.yml", w, "GITHUB_TOKEN 建的 tag 不會觸發 release，要 workflow_dispatch")
        self.assertIn("已存在", w, "電腦已推 tag 時要略過")
        self.assertIn("actions: write", w)


if __name__ == "__main__":
    unittest.main()
