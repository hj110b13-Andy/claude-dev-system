"""0.74.0 全面檢查 0.54 之後各版的修正（使用者 2026-12-24：「你幫我看看有沒有甚麼不完善或是還是會有問題的地方，全都改善」）。
每一條都先在 0.73.1 重現過問題。不連網、不叫模型。"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
import gate  # noqa: E402
import test_gate  # noqa: E402
import test_hooks_audit  # noqa: E402
from test_cloud_setup import SCRIPT, _working_bash  # noqa: E402

OK = {"ok": True, "problems": []}
BAD = {"ok": False, "problems": [{"type": "A", "quote": "q", "why": "w"}]}


class GateCommands(test_gate.Base):
    def blocked(self, cmd, tool="Bash"):
        gate.record_prompt("p", "做事")
        return bool(self.tool(tool, "p", command=cmd))

    def test_other_commands_on_a_gate_line_are_still_checked(self):
        for c in ("git push", "git add tools/gate.py && git push", "python3 - <<'E' && git push\nx\nE", "git -c user.name=x push", "git -C /a push",
                  *(f"python3 ~/.claude/claude-dev-system/tools/gate.py quick --do x{r}" for r in ("; git push", " | cat && git push", " && ls & git push", " || git push", "\ngit push")),
                  "git push && python3 tools/gate.py quick --do x", "git checkout -- .", "git restore a.py", "git clean -fd",
                  "echo \"it's\" && git push && echo 'a'", "grep epoch train.py && python train.py"):
            self.assertTrue(self.blocked(c), c)

    def test_text_and_lookups_pass(self):
        for c in ("cat <<-E > f\n\tgit push\n\tE\nls", "git log --oneline | grep push", "git tag -l", "git checkout main", "grep lr train.py | head", "git diff train.py",
                  "python3 ~/.claude/claude-dev-system/tools/gate.py quick --do 'git push'",
                  "cd /a && python3 tools/gate.py quick --do x \\\n --files a 2>&1 && git add a && git push",  # 確認沒過，後面不會跑
                  "py -3 \"C:/x/tools/gate.py\" status", "grep '<<<' a.txt"):
            self.assertFalse(self.blocked(c), c)

    def test_powershell_backslash_is_not_an_escape(self):
        self.assertTrue(self.blocked('Set-Location "C:\\a\\"; git push; Write-Output "x"', "PowerShell"))
        self.assertFalse(self.blocked("$m = @'\ngit push\n'@\nWrite-Output $m", "PowerShell"))


class GateState(test_gate.Base):
    def test_words_said_during_review_are_kept_and_unconfirmed(self):
        gate.record_prompt("s", "改 a.py")

        def late(*a, **k):
            gate.record_prompt("s", "還有 b.py 也要改")
            return OK
        with mock.patch.object(gate, "judge", side_effect=late):
            self.assertEqual(gate.confirm({"items": [{"u": ["1.1"], "do": "改 a.py 做法", "status": "same"}], "files": ["a.py"]}, "s", str(self.d)), [])
        self.assertEqual([(w["t"], w["ok"]) for w in gate.load("s")["words"]], [("改 a.py", True), ("還有 b.py 也要改", False)])

    def test_draft_is_judged_again_after_a_rejection(self):
        f = self.d / "d.txt"
        f.write_text("全部都完成了，沒有問題，一定沒錯。", encoding="utf-8")
        with mock.patch.object(gate, "judge", side_effect=[BAD, OK]) as j, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual([gate.draft_check("e", str(f)) for _ in range(3)], [1, 0, 0])
        self.assertEqual(j.call_count, 2, "通過之後沿用，不再花一次呼叫")

    def test_new_turn_resets_rejects(self):
        gate.record_prompt("s", "做事")
        st = gate.load("s")
        st["rejects"] = gate.MAX_REJECT
        gate.save("s", st)
        gate.new_turn({"session_id": "s"})
        self.assertEqual(gate.load("s")["rejects"], 0)

    def test_held_follows_the_running_program(self):
        with mock.patch.object(gate, "_streams_live", side_effect=[True, False]) as live:
            os.environ["CLAUDE_PID"] = "11"
            self.assertEqual([gate.held("s"), gate.held("s")], [False, False])
            self.assertEqual(live.call_count, 1, "同一個程式只查一次")
            os.environ["CLAUDE_PID"] = "22"
            self.assertTrue(gate.held("s"), "接續舊對話換了程式要重查")

    def test_unknown_held_is_retried_then_remembered(self):
        os.environ["CLAUDE_PID"] = "11"
        with mock.patch.object(gate, "_streams_live", return_value=None) as live:
            self.assertEqual([gate.held("s") for _ in range(5)], [True] * 5)
        self.assertEqual(live.call_count, 3)

    def test_no_model_call_when_hook_time_is_nearly_up(self):
        with mock.patch.object(gate, "DEADLINE", time.time() + 3), mock.patch.object(gate, "claude_exe", return_value="claude"), \
                mock.patch.object(gate, "_ask_once") as once:
            self.assertIsNone(self.real("sonnet", "s", "b"))
        once.assert_not_called()


class GateSettings(test_gate.Base):
    EXE = "C:/n/cds-claude.exe"

    def test_wrapper_only_touches_its_own_key(self):
        one = '{"claudeCode.claudeProcessWrapper":"C:/x/cds-claude.exe","a":1}'
        self.assertEqual(json.loads(gate.set_wrapper(one, self.EXE)), {gate.KEY: self.EXE, "a": 1})
        self.assertEqual(json.loads(gate.set_wrapper(one, None)), {"a": 1})
        for text in ('// {x}\n{\n  "a": 1, // c\n}\n', '{\n  "a": "/* x */", "b": 1\n}', '{"u": "http://x{"}', "{}", ""):
            new = gate.set_wrapper(text, self.EXE)
            self.assertEqual(gate.current_wrapper(new), self.EXE, text)
            self.assertIsNone(gate.current_wrapper(gate.set_wrapper(new, None)), text)
        self.assertIn('"a": 1, // c', gate.set_wrapper('// {x}\n{\n  "a": 1, // c\n}\n', self.EXE), "註解要留著")
        with self.assertRaises(ValueError):
            gate.set_wrapper("[]", self.EXE)

    def test_switch_keeps_keys_and_single_item_choice(self):
        gate.LOCAL.write_text('{"keys": {"x": "k"}, "gate": {"confirm": false}}', encoding="utf-8")
        self.assertIn("動手前確認", gate.switch(True))
        self.assertEqual(json.loads(gate.LOCAL.read_text(encoding="utf-8")), {"keys": {"x": "k"}, "gate": {"confirm": False}})
        gate.switch(False)
        gate.switch(True)
        self.assertEqual(json.loads(gate.LOCAL.read_text(encoding="utf-8")), {"keys": {"x": "k"}, "gate": True})

    def test_switch_never_overwrites_a_broken_file(self):
        gate.LOCAL.write_text('{"keys": ', encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(gate.main(["on"]), 1)
        self.assertEqual(gate.LOCAL.read_text(encoding="utf-8"), '{"keys": ')

    def test_running_exe_is_moved_aside(self):
        out, new = self.d / "cds-claude.exe", self.d / "new.exe"
        out.write_text("old", encoding="utf-8")
        new.write_text("new", encoding="utf-8")
        real = gate.shutil.copyfile
        busy = [PermissionError("使用中")]

        def copy(a, b):
            if busy:
                raise busy.pop()
            return real(a, b)
        with mock.patch.object(gate.shutil, "copyfile", side_effect=copy):
            self.assertIsNone(gate._replace_exe(new, out))
        self.assertEqual(out.read_text(encoding="utf-8"), "new")
        self.assertEqual([p.read_text(encoding="utf-8") for p in self.d.glob("cds-claude.old-*")], ["old"])


class HookFixes(test_hooks_audit.HookCase):
    def test_done_said(self):
        for t in ("我同意", "已經設好了", "網域都加上了", "都改好了。你看一下可以嗎？"):
            self.assertTrue(self.ug.done_said(t), t)
        for t in ("你都改完了嗎", "不同意", "你為什麼都改了", "都還沒改好了嗎？", "你確定都有改好了嗎", "", None):
            self.assertFalse(self.ug.done_said(t), t)

    def test_secrets_masked_but_plain_words_kept(self):
        for t in ("token：消耗得比較快一點", "token 消耗得比較快", "task-management-overview-page", "commit 31416be8f2a34b6c7d8e9f0a1b2c3d4e5f60718"):
            self.assertEqual(self.ug._bridge_text(t), t)
        for t, secret in (("密碼是 abcd1234", "abcd1234"), ("Bearer abcdefghijklmnop", "abcdefghijklmnop"), ("用 sk-abcdefghijklmnopqrstuv 這把", "sk-abcdef")):
            self.assertNotIn(secret, self.ug._bridge_text(t))

    def test_own_bridge_message_is_not_news(self):
        now = 1_800_000_000
        rows = [{"id": now * 1000 - i, "from": f"d{i}", "kind": "msg", "text": f"第 {i} 則"} for i in (1, 2)]
        st = Path(self.ug.STATE_DIR)
        (st / "bridge-said").mkdir(parents=True, exist_ok=True)
        (st / "bridge-said" / str(rows[0]["id"])).write_text("77", encoding="utf-8")
        (st / "bridge-recent.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"CLAUDE_PID": "77"}):
            m = self.ug.bridge_peers_msg({"session_id": "s"}, now)
        self.assertNotIn("第 1 則", m)
        self.assertIn("第 2 則", m)

    def test_bridge_wakeup_is_not_the_user(self):
        self.assertTrue(self.ug.sg_is_auto('<channel source="plugin:bridge:bridge" from="duet" id="1">做事</channel>'))
        self.assertFalse(self.ug.sg_is_auto('<channel source="telegram" from="andy">做事</channel>'), "別家 channel 可能是使用者本人")
        self.assertFalse(self.ug.sg_is_auto('幫我看 <channel source="bridge"> 這段'))

    def test_expired_sessions_are_dropped(self):
        p = Path(self.ug.LANG_STATE)
        p.write_text(json.dumps({"old": {"lang": "", "t": 1}}), encoding="utf-8")
        self.ug.lang_change_msg("new")
        self.assertEqual(list(json.loads(p.read_text(encoding="utf-8"))), ["new"])

    def test_failed_peer_fetch_is_not_retried_every_message(self):
        tool = self.home / "claude-dev-system" / "tools"
        tool.mkdir(parents=True)
        (tool / "bridge.py").write_text("", encoding="utf-8")
        self.ug.T0 = time.time()
        with mock.patch.dict(os.environ), mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 5)) as run:
            os.environ.pop("CDS_HOOK_TEST", None)
            for _ in range(3):
                self.ug.bridge_peers_msg({"session_id": "s"})
            self.assertEqual(run.call_count, 1)
            self.ug.T0 = time.time() - 14
            self.ug.bridge_peers_msg({"session_id": "s"}, now=time.time() + 9999)
            self.assertEqual(run.call_count, 1, "這次 hook 的時間快到了就不抓")

    def test_reply_check_only_gets_the_time_left_after_verify(self):
        def slow_verify(_):
            self.ug.T0 -= 170  # 當作驗證指令跑了 170 秒
        self.ug.verify_guard = slow_verify
        self.ug._gate = lambda name, payload: None
        self.run_main({"hook_event_name": "Stop", "session_id": "s", "cwd": str(self.proj)})
        self.assertLess(self.ug._tool_mod("gate").DEADLINE - time.time(), 10)

    def test_automatic_turn_resets_rejects_and_records_nothing(self):
        calls = []
        self.ug._gate = lambda name, payload: calls.append(name)
        self.usage()
        self.run_main({"hook_event_name": "UserPromptSubmit", "session_id": "s", "cwd": str(self.proj), "prompt": "<task-notification>x</task-notification>"})
        self.assertIn("new_turn", calls)
        self.assertNotIn("heard", calls)


class CloudScript(unittest.TestCase):
    def run_part(self, code, *args):
        bash = _working_bash()
        if not bash or os.name == "nt":
            self.skipTest("雲端腳本只在 Linux 跑")
        r = subprocess.run([bash, "-c", code, "x", *args], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_start_prints_only_updates_and_failures(self):
        with tempfile.TemporaryDirectory() as td:
            src = SCRIPT.read_text(encoding="utf-8").split("\ncase \"${1:-install}\" in")[0]
            Path(td, "s.sh").write_text(src, encoding="utf-8")
            code = f'export CLAUDE_CONFIG_DIR="{td}"; . "{td}/s.sh"; say "已是最新 1"; say "開關已套用"; say "update 結束碼 0"; say "更新 1 → 2"; say "❌ 壞了"; say "update 結束碼 3"'
            out = self.run_part('set -- "$1"; ' + code, "start")
            self.assertEqual([x.split("] ")[1] for x in out.splitlines()], ["更新 1 → 2", "❌ 壞了", "update 結束碼 3"])
            self.assertEqual(len(Path(td, "cds-cloud.log").read_text(encoding="utf-8").splitlines()), 6, "全部都要留在紀錄檔")
            self.assertEqual(len(self.run_part('set -- "$1"; ' + code, "install").splitlines()), 6)

    def test_log_is_trimmed(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "s.sh").write_text(SCRIPT.read_text(encoding="utf-8").split("\ncase \"${1:-install}\" in")[0], encoding="utf-8")
            Path(td, "cds-cloud.log").write_text("x" * 600_000, encoding="utf-8")
            self.run_part(f'export CLAUDE_CONFIG_DIR="{td}"; . "{td}/s.sh"')
            self.assertEqual(Path(td, "cds-cloud.log").stat().st_size, 100_000)

    def test_settings_written_by_replacing(self):
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn('json.dump(s, open(p, "w"', text)
        self.assertNotIn('json.dump(d, open(dst, "w"', text)
        body = text.split("<<'EOF'\n")[1].split("\nEOF")[0]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td, "settings.json")
            p.write_text('{"language": "chinese"}', encoding="utf-8")
            for _ in range(2):
                subprocess.run([sys.executable, "-X", "utf8", "-", str(p), "bash start", "py sl"], input=body, text=True, encoding="utf-8", check=True, capture_output=True)
            d = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual((d["language"], d["statusLine"]["command"], len(d["hooks"]["SessionStart"])), ("chinese", "py sl", 1))
            self.assertEqual(os.listdir(td), ["settings.json"])


class Tools(unittest.TestCase):
    def test_ffmpeg_always_has_a_limit(self):
        import video
        src = (ROOT / "tools" / "video.py").read_text(encoding="utf-8")
        for part in src.split("subprocess.run(")[1:]:
            self.assertIn("timeout=", part[:400], part[:120])
        r = video._ff([sys.executable, "-c", "import time; time.sleep(30)"], 0.5)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("逾時", r.stderr)

    def test_layout_results_survive_an_interrupted_write(self):
        from doctrans_lib import layout
        with tempfile.TemporaryDirectory() as td:
            f = Path(td, "dict.json")
            layout._save(f, {"a": "甲"})
            with mock.patch.object(layout.os, "replace", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                layout._save(f, {"a": "乙"})
            self.assertEqual(layout._load(f), {"a": "甲"})


class HookCount(unittest.TestCase):
    def test_texts_match_registered_events(self):
        """0.59.0 加了 MessageDisplay 變 8 個，設定視窗與文件還寫 7 個。"""
        from importlib import import_module
        sys.path.insert(0, str(ROOT / "installer"))
        n = len(import_module("cds.settings_ops").HOOK_SPECS)
        for f, word in (("installer/gui.py", "關掉＝{} 個事件"), ("installer/cds/gui_model.py", "的 {} 個 hook 條目"), ("README.md", "關掉後 {} 個事件"),
                        ("docs/ARCHITECTURE.md", "在 {} 個事件"), ("docs/web-sources.md", "（{} 個事件")):
            self.assertIn(word.format(n), (ROOT / f).read_text(encoding="utf-8"), f)


# 只借用上面兩個基底類別，不要在這裡重跑它們所在檔案的測試
del test_gate, test_hooks_audit

if __name__ == "__main__":
    unittest.main()
