"""hooks/usage_guard.py 的單元測試：查證／建議守門（Stop）、專案健康檢查與全域對照、工具後提醒、殘留程序／延後工作／磁碟清理、
派工補充（SubagentStart）、巡檢排程、agent 壓縮判定（SessionStart）、語言提醒、報告守門（PreToolUse／SubagentStop）。
全部用暫存資料夾（setUp 建、addCleanup 刪），不碰真實 ~/.claude、不打網路。健檢 fix-hook 補的回歸測試在 tests/test_hooks_audit.py。
直接執行 `py -3 tests/test_hooks.py` 與 `py -3 -m unittest tests.test_hooks` 跑的項數相同（健檢 HK-11：原本 unittest.main() 夾在檔案中間）。"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("usage_guard", REPO / "hooks" / "usage_guard.py")
ug = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ug)  # type: ignore[union-attr]


def transcript(path: Path, turns):
    lines = []
    for role, text in turns:
        if role == "user":
            lines.append({"type": "user", "message": {"role": "user", "content": text}})
        elif role == "tool":
            lines.append({"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": text}]}})
        else:
            lines.append({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}})
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")


LONG = "AI 會出現幻覺的原因有三層。" * 12


class SourceGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cds-hook-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tp = self.tmp / "t.jsonl"
        # 不可寫到使用者真實的 ~/.claude/state（0.11.8～0.11.16 的測試把「AI 幻覺的原因是什麼？」寫進了真實 source-guard.log）
        self._saved = (ug.STATE_DIR, ug.PA_STATE)
        ug.STATE_DIR = str(self.tmp / "state")
        ug.PA_STATE = str(self.tmp / "state" / "project-auto.json")

    def tearDown(self):
        ug.STATE_DIR, ug.PA_STATE = self._saved

    def run_hook(self, active=False):
        return ug.source_guard({"hook_event_name": "Stop", "transcript_path": str(self.tp), "stop_hook_active": active})

    def test_blocks_question_with_numbers_and_no_source(self):
        transcript(self.tp, [("user", "AI 幻覺的原因是什麼？"), ("tool", "x"),
                             ("assistant", LONG + "2024 年 Google AI 摘要建議披薩加膠水，OpenAI 2025 年發表論文。")])
        out = self.run_hook()
        self.assertIsNotNone(out)
        self.assertEqual(out["decision"], "block")
        self.assertIn("來源", out["reason"])
        self.assertIsNone(self.run_hook(active=True), "stop_hook_active 不再擋，避免迴圈")

    def test_passes_with_source_or_marker_or_code_or_statement(self):
        transcript(self.tp, [("user", "AI 幻覺的原因是什麼？"), ("assistant", LONG + "2024 年事件。來源：https://www.bbc.com/x（2026-11-02 查）")])
        self.assertIsNone(self.run_hook(), "有來源段放行")
        transcript(self.tp, [("user", "AI 幻覺的原因是什麼？"), ("assistant", LONG + "例如 2024 年。〔不含待查證事實〕")])
        self.assertIsNone(self.run_hook(), "標記放行")
        transcript(self.tp, [("user", "幫我看這段怎麼改？"), ("assistant", LONG + "改了 2024 年的欄位：```py\nx=1\n```")])
        self.assertIsNone(self.run_hook(), "程式碼區塊不擋")
        transcript(self.tp, [("user", "把報告整理成三段"), ("assistant", LONG + "2024 年營收 120 億元。")])
        self.assertIsNone(self.run_hook(), "不是問句不擋")
        transcript(self.tp, [("user", "幾點開門？"), ("assistant", "早上 9 點，來源見官網")])
        self.assertIsNone(self.run_hook(), "短回覆不擋")
        transcript(self.tp, [("user", "AI 幻覺的原因是什麼？"), ("assistant", LONG + "它只是在接著寫最像的字。")])
        self.assertIsNone(self.run_hook(), "沒有數字不擋")

    def test_local_data_counts_as_source(self):
        """0.16.0：Stock-web 11/8～11/9 數字全來自本機回測報告仍被退回 3 次。"""
        q = "這個出場規則回測結果怎麼樣？"
        body = LONG + "年化 12.3%，2025 年回落 8%。"
        for tail in ("（docs/research/exit-2026-11-08.md）", "見 .cache/backtest/run-s1.log", "scripts/backtest/exitStrategy.ts 跑出",
                     "報告 exit-report.md", "（本站資料）", "以上為本機報告數字", "docs\\research\\x.md",
                     "已更新 PROGRESS.md；數字見 docs/backtest/2026-11-09a-confirm-list-result.md"):
            transcript(self.tp, [("user", q), ("assistant", body + tail)])
            self.assertIsNone(self.run_hook(), tail)
        # 反例：沒有本機路徑也沒有標記 → 仍退回；只提到資料夾名稱、網域不算
        # 0.16.2：只順口提到工作文件／設定檔不算出處（使用者 11/9 同意收緊：「改」）
        for tail in ("", "根據新聞報導。", "可參考 docs 資料夾。", "見 example.com 說明。", "版本 3.14 更新。",
                     "已更新 PROGRESS.md。", "規則寫在 CLAUDE.md 與 README.md", "見 docs/progress.md", "改了 package.json",
                     ".claude/skills/x/SKILL.md 已同步"):
            transcript(self.tp, [("user", q), ("assistant", body + tail)])
            out = self.run_hook()
            self.assertIsNotNone(out, tail)

    def test_last_turn_only_and_disabled(self):
        transcript(self.tp, [("user", "台北 101 幾公尺？"), ("assistant", LONG + "508 公尺。"),
                             ("user", "謝謝，再整理一下重點"), ("assistant", LONG + "重點是 508 公尺。")])
        self.assertIsNone(self.run_hook(), "只看最後一輪，最後一句不是問句")
        old = ug.SG_LOCAL
        ug.SG_LOCAL = str(self.tmp / "local.json")
        (self.tmp / "local.json").write_text(json.dumps({"sourceGuard": False}), encoding="utf-8")
        try:
            transcript(self.tp, [("user", "台北 101 幾公尺？"), ("assistant", LONG + "508 公尺。")])
            self.assertIsNone(self.run_hook(), "local.json sourceGuard=false 關閉")
        finally:
            ug.SG_LOCAL = old
        self.assertEqual(ug.sg_judge(None, None), None)


class Health(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cds-health-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self._saved = (ug.STATE_DIR, ug.PA_STATE, ug.CONFIG)
        ug.STATE_DIR = str(self.tmp / "state")
        ug.PA_STATE = str(self.tmp / "state" / "project-auto.json")
        ug.CONFIG = str(self.tmp / "no-global.json")
        self.proj = self.tmp / "proj"
        (self.proj / ".claude").mkdir(parents=True)
        (self.proj / ".git").mkdir()

    def tearDown(self):
        ug.STATE_DIR, ug.PA_STATE, ug.CONFIG = self._saved

    def test_stale_index_big_docs_and_daily_once(self):
        import os
        import time
        idx = self.proj / ".claude" / "project-scan.json"
        idx.write_text(json.dumps({"version": 2, "problems": []}), encoding="utf-8")
        old = time.time() - 3600
        os.utime(idx, (old, old))
        for i in range(25):
            (self.proj / f"m{i}.py").write_text("x=1", encoding="utf-8")
        (self.proj / "CLAUDE.md").write_text("規則" + chr(10) * 200, encoding="utf-8")
        (self.proj / "PROGRESS.md").write_text("x" + chr(10) * 650, encoding="utf-8")
        probs = ug.project_health(str(self.proj))
        self.assertEqual(len(probs), 3, probs)
        self.assertIn("改過 2", probs[0])
        m = ug.health_msg(str(self.proj))
        self.assertIn("專案健康檢查", m)
        self.assertIsNone(ug.health_msg(str(self.proj)), "同一天只提醒一次")
        self.assertIn("專案健康檢查", ug.health_msg(str(self.proj), force=True), "壓縮後每次都看")
        (self.proj / ".claude" / "dispatch-config.json").write_text(json.dumps({"projectAutomation": {"claudeMdMaxLines": 0, "staleFiles": 0, "progressMaxLines": 0}}), encoding="utf-8")
        self.assertEqual(ug.project_health(str(self.proj)), [], "專案可改門檻或設 0 關閉；剩 KB 檢查，200 行 < 20 KB")

    def test_big_files_from_index_with_exceptions(self):
        idx = self.proj / ".claude" / "project-scan.json"
        idx.write_text(json.dumps({"version": 1, "problems": []}), encoding="utf-8")
        probs = ug.project_health(str(self.proj))
        self.assertTrue(any("舊版掃描" in p for p in probs), probs)
        idx.write_text(json.dumps({"version": 2, "maxLines": 800, "problems": [
            {"kind": "big-file", "file": "scripts/backtest/exitStrategy.ts", "detail": "6588 行 > 800（腳本）"},
            {"kind": "big-file", "file": "scripts/once.ts", "detail": "900 行 > 800（腳本）"},
            {"kind": "cycle", "files": ["a", "b"], "detail": "x"}]}), encoding="utf-8")
        (self.proj / ".claude" / "dispatch-config.json").write_text(json.dumps({"projectAutomation": {"bigFileExceptions": {
            "scripts/once.ts": "一次性回填，不再修改", "scripts/backtest/exitStrategy.ts": " "}}}), encoding="utf-8")
        (self.proj / "scripts" / "backtest").mkdir(parents=True)
        es = self.proj / "scripts" / "backtest" / "exitStrategy.ts"
        es.write_text("x;" + chr(10) * 1000, encoding="utf-8")
        (self.proj / "scripts" / "once.ts").write_text("x;" + chr(10) * 900, encoding="utf-8")
        probs = ug.project_health(str(self.proj))
        big = [p for p in probs if "行數上限" in p]
        self.assertEqual(len(big), 1, probs)
        self.assertIn("exitStrategy.ts", big[0], "原因空白不算例外")
        self.assertIn("現在 1000 行", big[0], "報實際行數，不報索引裡的舊數字")
        self.assertNotIn("once.ts", big[0], "有寫原因的例外不提醒")
        self.assertIn("cds-modularize", big[0])
        # 0.16.0：Stock-web exitStrategy.ts 已拆成 26 行，索引沒重跑仍一直報 6588 行
        es.write_text("x;" + chr(10) * 26, encoding="utf-8")
        self.assertFalse(any("行數上限" in p for p in ug.project_health(str(self.proj))), "已不超標不報")
        es.unlink()
        self.assertFalse(any("行數上限" in p for p in ug.project_health(str(self.proj))), "檔案已不在不報")

    def test_progress_kb_limit_and_per_session(self):
        # Stock-web 2026-11-03：PROGRESS.md 510 行卻 355 KB，只看行數抓不到
        (self.proj / "PROGRESS.md").write_text(("長" * 900 + chr(10)) * 50, encoding="utf-8")
        probs = ug.project_health(str(self.proj))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("KB（上限 100 KB）", probs[0])
        self.assertIn("專案健康檢查", ug.health_msg(str(self.proj), session_id="old"))
        self.assertIsNone(ug.health_msg(str(self.proj), session_id="old"), "同一場對話當天只一次")
        self.assertIn("專案健康檢查", ug.health_msg(str(self.proj), session_id="new"), "同一天新開的對話也要收到")

    def test_align_on_minor_version_change(self):
        ver = self.tmp / "VERSION"
        saved = ug.SYS_VERSION
        ug.SYS_VERSION = str(ver)
        try:
            ver.write_text("0.13.0", encoding="utf-8")
            self.assertIsNone(ug.align_msg(str(self.proj), "s1"), "沒有 CLAUDE.md 不對照（交給 init）")
            (self.proj / "CLAUDE.md").write_text("規則", encoding="utf-8")
            m = ug.align_msg(str(self.proj), "s1")
            self.assertIn("全域系統對照", m)
            self.assertIn("還沒對照過", m)
            self.assertIsNone(ug.align_msg(str(self.proj), "s2"), "同一版只一次")
            ver.write_text("0.13.4", encoding="utf-8")
            self.assertIsNone(ug.align_msg(str(self.proj), "s3"), "修訂號不觸發")
            ver.write_text("0.14.0", encoding="utf-8")
            self.assertIsNone(ug.align_msg(str(self.proj), "s4"), "0.25.0：同一個專案當天已對照過，再升版也不再要求")
            ver.write_text("0.14.1", encoding="utf-8")
            self.assertIsNone(ug.align_msg(str(self.proj), "s4b"))
            m = ug.align_msg(str(self.proj), "s4", today="2999-01-02")
            self.assertIn("從 0.13.0 更新到 0.14.1", m, "隔天第一則：從上次對照的版本算起")
            self.assertNotIn("過時條文", m, "沒寫死 pull --rebase 不提")
            ver.write_text("0.15.0", encoding="utf-8")
            self.assertIsNone(ug.align_msg(str(self.proj), "s5", mark_only=True, today="2999-01-03"), "init／audit 那則只記錄")
            self.assertIsNone(ug.align_msg(str(self.proj), "s6", today="2999-01-04"))
            (self.proj / ".claude" / "dispatch-config.json").write_text(json.dumps({"projectAutomation": {"alignOnUpdate": False}}), encoding="utf-8")
            ver.write_text("0.16.0", encoding="utf-8")
            self.assertIsNone(ug.align_msg(str(self.proj), "s7"), "專案可關閉")
        finally:
            ug.SYS_VERSION = saved

    def test_align_points_out_hardcoded_pull_rebase(self):
        """0.16.0：Stock-web CLAUDE.md 寫死「push 前 git pull --rebase」，11/8 rebase 把多個 merge 拆成直線、卡衝突。"""
        ver = self.tmp / "VERSION"
        saved = ug.SYS_VERSION
        ug.SYS_VERSION = str(ver)
        try:
            ver.write_text("0.16.0", encoding="utf-8")
            (self.proj / "CLAUDE.md").write_text("規則" + chr(10) + "- push 前 `git pull --rebase`；" + chr(10), encoding="utf-8")
            sk = self.proj / ".claude" / "skills" / "push-gate"
            sk.mkdir(parents=True)
            (sk / "SKILL.md").write_text("ok" + chr(10) + "git pull --rebase=merges 可以" + chr(10) + "git pull -r origin main" + chr(10), encoding="utf-8")
            m = ug.align_msg(str(self.proj), "s1")
            self.assertIn("CLAUDE.md:2", m)
            self.assertIn(".claude/skills/push-gate/SKILL.md:3", m)
            self.assertNotIn("SKILL.md:2", m, "--rebase=merges 是對的寫法")
            self.assertIn("--no-rebase", m)
        finally:
            ug.SYS_VERSION = saved

    def test_count_stale_skips_gitignored(self):
        import subprocess
        subprocess.run(["git", "init", "-q", str(self.proj)], check=True)
        (self.proj / ".gitignore").write_text("docs/eval/" + chr(10) + "*.log" + chr(10), encoding="utf-8")
        (self.proj / "docs" / "eval").mkdir(parents=True)
        for i in range(30):
            (self.proj / "docs" / "eval" / f"r{i}.json").write_text("{}", encoding="utf-8")
            (self.proj / f"run{i}.log").write_text("x", encoding="utf-8")
        (self.proj / "src.py").write_text("x=1", encoding="utf-8")
        n, _ = ug._count_stale(str(self.proj))
        self.assertEqual(n, 2, "只算 .gitignore 和 src.py，被排除的 60 個檔不算（與 project-scan --check 同一套）")

    def _scan(self):
        import subprocess
        import sys
        tool = Path(ug.__file__).resolve().parent.parent / "tools" / "project-scan.py"
        return subprocess.run([sys.executable, str(tool), str(self.proj)], capture_output=True, check=True)

    def test_count_stale_fresh_clone_is_not_changed(self):
        """重新 clone：內容沒變、修改時間全變新（0.61.1，Stock-web 雲端報 4,958 個、實際 21 個）。"""
        import os
        import time
        for i in range(30):
            (self.proj / f"m{i}.py").write_text(f"x={i}", encoding="utf-8")
        self._scan()
        later = time.time() + 3600
        for i in range(30):
            os.utime(self.proj / f"m{i}.py", (later, later))
        self.assertEqual(ug._count_stale(str(self.proj)), (0, False))
        self.assertFalse(any("盤點索引" in p for p in ug.project_health(str(self.proj))))
        (self.proj / "m0.py").write_text("x=99", encoding="utf-8")
        (self.proj / "m1.py").unlink()
        (self.proj / "new.py").write_text("y=1", encoding="utf-8")
        self.assertEqual(ug._count_stale(str(self.proj)), (3, False), "改 1、刪 1、新增 1 都要算")
        for i in range(2, 25):
            (self.proj / f"m{i}.py").write_text("changed", encoding="utf-8")
        self.assertTrue(any("改過 26 個檔" in p for p in ug.project_health(str(self.proj))), "真的超過門檻照樣提醒")
        self.assertEqual(ug._count_stale(str(self.proj), budget=-1), (0, True), "超時只回已確認的，不把沒看到的當成刪除")

    def test_compact_reinjects_and_suggests_new_session(self):
        msgs = [ug.compact_msg(str(self.proj), "sess-1") for _ in range(3)]
        self.assertTrue(all("壓縮後重新開工" in m for m in msgs))
        self.assertNotIn("建議開新對話", msgs[1])
        self.assertIn("已被壓縮 3 次", msgs[2])
        self.assertIn("壓縮後重新開工", ug.compact_msg(None, None), "沒有 cwd 也給開工清單")


class ToolReminders(unittest.TestCase):
    """0.14.0：使用者「這五項都做」——改安裝副本、背景任務巡檢、波及範圍、共用目錄 git、驗證 skill。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cds-remind-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self._saved = (ug.HOME, ug.STATE_DIR, ug.PA_STATE, ug.CONFIG)
        ug.HOME = str(self.tmp / "home")
        ug.STATE_DIR = str(self.tmp / "state")
        ug.PA_STATE = str(self.tmp / "state" / "project-auto.json")
        ug.CONFIG = str(self.tmp / "no-global.json")
        self.proj = self.tmp / "proj"
        (self.proj / ".claude").mkdir(parents=True)
        (self.proj / ".git").mkdir()

    def tearDown(self):
        ug.HOME, ug.STATE_DIR, ug.PA_STATE, ug.CONFIG = self._saved

    def r(self, name, sid="s1", **ti):
        return ug.tool_reminders({"tool_name": name, "tool_input": ti, "session_id": sid, "cwd": str(self.proj)})

    def test_installed_copy(self):
        hook = Path(ug.HOME) / "claude-dev-system" / "hooks" / "usage_guard.py"
        m = self.r("Edit", file_path=str(hook))
        self.assertTrue(any("改到安裝副本" in x for x in m), m)
        self.assertEqual(self.r("Edit", file_path=str(hook)), [], "同一場對話同一檔只一次")
        cfg = Path(ug.HOME) / "claude-dev-system" / "config" / "dispatch-config.json"
        self.assertEqual(self.r("Edit", file_path=str(cfg)), [], "設定檔本來就給使用者改")
        sk = Path(ug.HOME) / "skills" / "cds-x"
        sk.mkdir(parents=True)
        self.assertEqual(self.r("Write", file_path=str(sk / "SKILL.md")), [], "不是本工具裝的 skill 不管")
        (sk / ".claude-dev-system").write_text("x", encoding="utf-8")
        self.assertTrue(any("安裝副本" in x for x in self.r("Write", file_path=str(sk / "SKILL.md"))))

    def test_background_task_check(self):
        self.assertEqual(self.r("Bash", command="ls"), [], "前景指令不提醒")
        m = self.r("Bash", command="npm test", run_in_background=True)
        self.assertTrue(any("CronCreate" in x and "15 分鐘" in x for x in m), m)
        self.assertEqual(self.r("Agent", prompt="x"), [], "同一場對話只一次")
        self.assertTrue(self.r("Agent", sid="s2", prompt="x"), "別場對話照提醒")
        (self.proj / ".claude" / "dispatch-config.json").write_text(json.dumps({"taskCheck": {"enabled": False}}), encoding="utf-8")
        self.assertEqual(self.r("Agent", sid="s3", prompt="x"), [], "taskCheck 關掉不提醒")

    def test_background_task_auto_moved_and_each_task(self):
        """0.14.1：逾時自動移到背景也提醒；每個任務各一次（使用者「全域15分鐘的巡查呢？」）"""
        def bash(sid, resp, **ti):
            return ug.tool_reminders({"tool_name": "Bash", "tool_input": {"command": "npm test", **ti}, "tool_response": resp, "session_id": sid, "cwd": str(self.proj)})
        moved = {"stdout": "", "stderr": "", "backgroundTaskId": "abc123", "timedOutAfterMs": 120000}
        self.assertTrue(any("CronCreate" in x for x in bash("t1", moved)), "沒有 run_in_background，只有結果顯示移到背景")
        self.assertEqual(bash("t1", moved), [], "同一任務只一次")
        self.assertTrue(any("CronCreate" in x for x in bash("t1", {"backgroundTaskId": "def456"}, run_in_background=True)), "排程可能已刪：新任務要再提醒")
        self.assertTrue(any("CronCreate" in x for x in bash("t2", "Command was moved to the background (ID: xyz789). Output is being written")), "文字格式也認得")
        self.assertEqual(bash("t3", {"stdout": "ok"}), [], "一般前景指令不提醒")
        self.assertEqual(bash("t3", "ok"), [], "文字結果也不誤判")

    def test_blast_radius_from_index(self):
        (self.proj / ".claude" / "project-scan.json").write_text(json.dumps({"version": 2, "mostDepended": [["src/lib/cache.ts", 72], ["src/a.ts", 2]]}), encoding="utf-8")
        m = self.r("Edit", file_path=str(self.proj / "src" / "lib" / "cache.ts"))
        self.assertTrue(any("cds-blast-radius" in x and "72" in x for x in m), m)
        self.assertEqual(self.r("Edit", file_path=str(self.proj / "src" / "lib" / "cache.ts")), [])
        self.assertEqual(self.r("Edit", file_path=str(self.proj / "src" / "a.ts")), [], "引用 < 3 不提醒")

    def test_shared_dir_git(self):
        for cmd in ("git add -A", "git add .", "git stash", "git reset --hard HEAD", "git clean -fd", "cd x && git add --all && git commit -m y"):
            self.assertTrue(any("共用工作目錄" in x for x in self.r("Bash", sid=cmd, command=cmd)), cmd)
        for cmd in ("git add src/a.ts", "git stash list", "git status", "git add ./src/a.ts", "git commit -- a.py"):
            self.assertEqual(self.r("Bash", sid=cmd, command=cmd), [], cmd)

    SHARED_YES = ("git add -A", "cd x && git add -A", "git add . && git commit -m x", "git stash", "foo; git reset --hard HEAD~1",
                  "git add -A; git commit -m x", "echo hi\ngit add -A", "cat <<'EOF'\nx\nEOF\ngit stash")
    SHARED_NO = ("grep -n \"git add -A\" file", "echo 'git add -A'", "git commit -m \"不要用 git add -A\"",
                 "cat > x.py <<'EOF'\nre.search(r'git add (-A|--all|\\.)(\\s|$)', s)\ngit add -A\nEOF\npy -3 x.py",
                 "py -3 - <<EOF\nprint('git stash')\nEOF", "py -3 -c \"print('git stash')\"", "git log --grep=\"git reset --hard\"",
                 "git stash list", "git stash show -p", "git commit -m \"a; git stash\"")

    def test_shared_dir_git_only_when_executed(self):
        """只有真的被 shell 當指令執行才提醒；字樣出現在 grep／echo／commit 訊息／heredoc 內文／-c 字串不算。"""
        for cmd in self.SHARED_YES:
            self.assertTrue(any("共用工作目錄" in x for x in self.r("Bash", sid=cmd, command=cmd)), cmd)
        for cmd in self.SHARED_NO:
            self.assertEqual(self.r("Bash", sid=cmd, command=cmd), [], cmd)
        self.assertTrue(any("共用工作目錄" in x for x in self.r("PowerShell", sid="ps", command="git add -A; git commit -m x")))

    def test_main_still_reminds_when_usage_fetch_fails(self):
        import io
        import contextlib
        saved = (ug.fetch, ug.USAGE, ug.BOARD_FILE, sys.stdin)
        ug.fetch = lambda: None  # 離線／憑證過期
        saved_cp = ug._usage_via_claude_p
        ug._usage_via_claude_p = lambda sync: False  # 不在測試裡真的叫 claude
        self.addCleanup(setattr, ug, "_usage_via_claude_p", saved_cp)
        ug.USAGE = str(self.tmp / "state" / "usage.json")
        ug.BOARD_FILE = str(self.tmp / "state" / "board.md")
        sys.stdin = io.StringIO(json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "git add -A"},
                                            "session_id": "m1", "cwd": str(self.proj)}))
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                ug.main()
        finally:
            ug.fetch, ug.USAGE, ug.BOARD_FILE, sys.stdin = saved
        self.assertIn("hookSpecificOutput", buf.getvalue(), "讀不到用量也要照常注入其他提醒")

    def test_verify_skill_health(self):
        self.assertFalse(ug._needs_verify_skill(str(self.proj)), "沒有畫面不提醒")
        (self.proj / "package.json").write_text(json.dumps({"scripts": {"dev": "next dev"}}), encoding="utf-8")
        self.assertTrue(any("cds-verify-app" in p for p in ug.project_health(str(self.proj))))
        (self.proj / ".claude" / "skills" / "verify-proj").mkdir(parents=True)
        (self.proj / ".claude" / "skills" / "verify-proj" / "SKILL.md").write_text("x", encoding="utf-8")
        self.assertFalse(ug._needs_verify_skill(str(self.proj)))



class SessionUpkeep(unittest.TestCase):
    """0.16.0：殘留程序（C）、延後工作（E）、對話暫存（I）。全部節流、只提醒。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cds-upkeep-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self._saved = (ug.HOME, ug.STATE_DIR, ug.PA_STATE, ug.CONFIG, ug.DEFERRED, dict(ug._TOOL_CACHE))
        ug.HOME = str(self.tmp / "home")
        ug.STATE_DIR = str(self.tmp / "state")
        ug.PA_STATE = str(self.tmp / "state" / "project-auto.json")
        ug.CONFIG = str(self.tmp / "no-global.json")
        ug.DEFERRED = str(self.tmp / "state" / "deferred-jobs.json")
        self.proj = self.tmp / "proj"
        (self.proj / ".claude").mkdir(parents=True)

    def tearDown(self):
        ug.HOME, ug.STATE_DIR, ug.PA_STATE, ug.CONFIG, ug.DEFERRED, cache = self._saved
        ug._TOOL_CACHE.clear()
        ug._TOOL_CACHE.update(cache)

    def test_proc_msg_throttled_once_per_pid(self):
        import types
        calls = []
        groups = [{"pid": 4242, "name": "bash.exe", "minutes": 300, "orphan": False, "children": [{"pid": 5, "name": "tail.exe", "cmd": "tail"}],
                   "cmd": "until [ $(grep -c FULL run-s1.log) -ge 13 ]; do sleep 10; done"}]

        def sl(mins, cwd):
            calls.append(mins)
            return list(groups)
        fake = types.SimpleNamespace(session_leftovers=sl, fmt=lambda g: "PID " + ",".join(str(x["pid"]) for x in g))
        ug._TOOL_CACHE["procs"] = fake
        st = {}
        m = ug.proc_msg(str(self.proj), "s1", st, now=1000.0)
        self.assertIn("殘留程序", m)
        self.assertIn("4242", m)
        self.assertIn("不要自動結束", m)
        self.assertEqual(calls, [60.0], "門檻預設 60 分鐘")
        self.assertIsNone(ug.proc_msg(str(self.proj), "s1", st, now=1000.0 + 60), "10 分鐘內不再查")
        self.assertEqual(len(calls), 1)
        self.assertIsNone(ug.proc_msg(str(self.proj), "s1", st, now=1000.0 + 700), "同一個 PID 只提醒一次")
        self.assertEqual(len(calls), 2)
        groups.append({**groups[0], "pid": 4343})
        self.assertIn("4343", ug.proc_msg(str(self.proj), "s1", st, now=1000.0 + 1400))
        (self.proj / ".claude" / "dispatch-config.json").write_text(json.dumps({"procCheck": {"enabled": False}}), encoding="utf-8")
        self.assertIsNone(ug.proc_msg(str(self.proj), "s2", {}, now=5000.0), "可關閉")

    def test_deferred_only_this_project(self):
        # 0.26.1：延後清單所有專案共用，提醒只提這個專案登記的（claude-dev-system 的對話被叫去跑 Stock-web 的工作）
        import importlib.util
        import types
        spec = importlib.util.spec_from_file_location("resgate_real", REPO / "tools" / "resgate.py")
        rg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rg)
        other = self.tmp / "other-proj"
        other.mkdir()
        (self.proj / ".git").mkdir(exist_ok=True)
        wt = self.proj / ".claude" / "worktrees" / "agent-x"
        wt.mkdir(parents=True)
        Path(ug.DEFERRED).parent.mkdir(parents=True, exist_ok=True)
        Path(ug.DEFERRED).write_text(json.dumps({"items": [
            {"id": 1, "project": str(other), "desc": "別的專案的 tsc", "rerun": "npx tsc"},
            {"id": 2, "project": str(wt), "desc": "這個專案 worktree 的回測", "rerun": "npm run bt"},
            {"id": 3, "project": str(self.proj / "名稱被當成子路徑"), "desc": "用名稱登記的"}]}, ensure_ascii=False), encoding="utf-8")
        ug._TOOL_CACHE["resgate"] = types.SimpleNamespace(load_cfg=lambda cwd: {"minFreeMemGB": 3.0}, enough=lambda cfg: (True, 4.0, 3.0),
                                                          same_project=rg.same_project)
        try:
            m = ug.deferred_msg(str(self.proj), "s1", {}, now=10_000.0)
            self.assertIn("#2", m)
            self.assertNotIn("別的專案的 tsc", m)
            self.assertIn("另有 1 項屬於其他專案", m)
            self.assertIn("延後清單有 2 項", ug._deferred_hint(str(self.proj)))
            self.assertIn("#1", ug.deferred_msg(str(other), "s2", {}, now=10_000.0))
            lonely = self.tmp / "third"
            lonely.mkdir()
            self.assertIsNone(ug.deferred_msg(str(lonely), "s3", {}, now=10_000.0), "這個專案沒有登記的就不提醒")
            self.assertEqual(ug._deferred_hint(str(lonely)), "")
        finally:
            ug._TOOL_CACHE.pop("resgate", None)

    def test_deferred_hint_and_msg(self):
        import types
        self.assertEqual(ug._deferred_hint(), "", "清單空的不提")
        Path(ug.DEFERRED).parent.mkdir(parents=True, exist_ok=True)
        Path(ug.DEFERRED).write_text(json.dumps({"items": [{"id": 3, "project": "C:/p", "desc": "回測 s1", "rerun": "npm run bt"},
                                                           {"id": 4, "project": "C:/p", "desc": "build"}]}, ensure_ascii=False), encoding="utf-8")
        self.assertIn("延後清單有 2 項", ug._deferred_hint())
        free = [2.0]
        ug._TOOL_CACHE["resgate"] = types.SimpleNamespace(load_cfg=lambda cwd: {"minFreeMemGB": 3.0},
                                                          enough=lambda cfg: (free[0] >= 3.0, free[0], 3.0))
        st = {}
        self.assertIsNone(ug.deferred_msg(str(self.proj), "s1", st, now=10_000.0), "記憶體還不夠不提醒")
        free[0] = 4.0
        m = ug.deferred_msg(str(self.proj), "s1", st, now=10_000.0)
        self.assertIn("#3", m)
        self.assertIn("回測 s1", m)
        self.assertIn("跑一個再查一次", m)
        self.assertIsNone(ug.deferred_msg(str(self.proj), "s1", st, now=10_100.0), "10 分鐘內只一次")
        # 背景任務巡檢提醒也帶延後清單
        r = ug.tool_reminders({"tool_name": "Agent", "tool_input": {"prompt": "x"}, "session_id": "s9", "cwd": str(self.proj)})
        self.assertTrue(any("延後清單有 2 項" in x for x in r), r)

    def test_temp_msg_weekly(self):
        root = self.tmp / "claude"
        (root / "abc" / "s1").mkdir(parents=True)
        (root / "abc" / "s1" / "big.bin").write_bytes(b"x" * 5000)
        (self.proj / ".claude" / "dispatch-config.json").write_text(json.dumps({"cleanup": {"claudeTempWarnGB": 0.000001, "remindDays": 7}}), encoding="utf-8")
        st = {}
        m = ug.temp_msg(str(self.proj), st, now=1_000_000.0, root=str(root))
        self.assertIn("cleanup.py --only temp", m)
        self.assertIn("只提醒", m)
        self.assertIsNone(ug.temp_msg(str(self.proj), st, now=1_000_000.0 + 2 * 86400, root=str(root)), "7 天內不再提醒")
        self.assertIsNotNone(ug.temp_msg(str(self.proj), st, now=1_000_000.0 + 8 * 86400, root=str(root)))
        (self.proj / ".claude" / "dispatch-config.json").write_text(json.dumps({"cleanup": {"claudeTempWarnGB": 1}}), encoding="utf-8")
        self.assertIsNone(ug.temp_msg(str(self.proj), {}, now=1.0, root=str(root)), "沒超過不提醒")
        self.assertTrue((root / "abc" / "s1" / "big.bin").exists(), "只提醒不刪")


class SubagentBrief(unittest.TestCase):
    """0.21.0：agent 開工時補語言、工作目錄與分支、記憶路徑、自我核對清單（使用者：agent「不知道是不遵守還是不會看」）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.old = (ug.HOME, ug.CONFIG)
        ug.HOME = str(self.tmp / "home")
        ug.CONFIG = str(self.tmp / "home" / "claude-dev-system" / "config" / "dispatch-config.json")
        (self.tmp / "home").mkdir()
        (self.tmp / "home" / "settings.json").write_text(json.dumps({"language": "chinese"}), encoding="utf-8")
        self.proj = self.tmp / "projects" / "slug"
        (self.proj / "memory").mkdir(parents=True)
        (self.proj / "memory" / "MEMORY.md").write_text("- [x](x.md) — y", encoding="utf-8")
        self.cwd = self.tmp / "work"
        self.cwd.mkdir()

    def tearDown(self):
        ug.HOME, ug.CONFIG = self.old

    def payload(self, agent_type="general-purpose"):
        return {"hook_event_name": "SubagentStart", "cwd": str(self.cwd), "agent_type": agent_type,
                "transcript_path": str(self.proj / "s.jsonl")}

    def test_full_brief_has_language_cwd_memory_and_checklist(self):
        msg = ug.subagent_brief(self.payload())
        self.assertIn("chinese", msg)
        self.assertIn(str(self.cwd), msg)
        self.assertIn(str(self.proj / "memory"), msg)
        for key in ("web-quick.md", "resgate.py run", "git branch --show-current", "背景程序"):
            self.assertIn(key, msg)

    def test_readonly_agents_get_language_only(self):
        msg = ug.subagent_brief(self.payload("Explore"))
        self.assertIn("chinese", msg)
        self.assertNotIn("工作目錄", msg)
        self.assertNotIn("長期記憶", msg)

    def test_no_memory_index_no_memory_line_and_can_disable(self):
        (self.proj / "memory" / "MEMORY.md").unlink()
        self.assertNotIn("長期記憶", ug.subagent_brief(self.payload()))
        (self.cwd / ".claude").mkdir()
        (self.cwd / ".claude" / "dispatch-config.json").write_text(json.dumps({"subagentBrief": {"enabled": False}}), encoding="utf-8")
        self.assertIsNone(ug.subagent_brief(self.payload()))

    def test_installer_registers_subagent_start(self):
        sys.path.insert(0, str(REPO / "installer"))
        try:
            from cds import settings_ops
        finally:
            sys.path.pop(0)
        self.assertIn(("SubagentStart", None), settings_ops.HOOK_SPECS)
        s, rec = settings_ops.add_hooks({}, "py -3 x.py # claude-dev-system")
        self.assertEqual(len(s["hooks"]["SubagentStart"]), 1)


class PatrolReminder(unittest.TestCase):
    """0.25.0：這場對話已有巡檢排程就不再提醒；排程刪掉後再派背景任務才提醒。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.old = (ug.STATE_DIR, ug.PA_STATE, ug.CONFIG)
        ug.STATE_DIR = str(self.tmp / "state")
        ug.PA_STATE = str(self.tmp / "state" / "project-auto.json")
        ug.CONFIG = str(self.tmp / "nope.json")

    def tearDown(self):
        ug.STATE_DIR, ug.PA_STATE, ug.CONFIG = self.old

    def post(self, name, sid="s1", **kw):
        return ug.tool_reminders({"hook_event_name": "PostToolUse", "tool_name": name, "session_id": sid, "cwd": str(self.tmp),
                                  "tool_input": kw.pop("tool_input", {}), **kw})

    def patrol(self, out):
        return any("背景任務巡檢" in x for x in out)

    def test_no_reminder_while_patrol_cron_exists_and_again_after_delete(self):
        self.assertTrue(self.patrol(self.post("Agent", tool_response={"agentId": "a1"})), "還沒有排程：提醒")
        self.post("CronCreate", tool_input={"cron": "*/15 * * * *", "prompt": "巡檢：列出所有進行中的背景任務與 agent"},
                  tool_response="Scheduled recurring job 684f6925 (Every 15 minutes).")
        self.assertFalse(self.patrol(self.post("Agent", tool_response={"agentId": "a2"})), "排程還在：不再提醒")
        self.assertFalse(self.patrol(self.post("Bash", tool_input={"command": "x", "run_in_background": True}, tool_response={"backgroundTaskId": "b1"})))
        self.post("CronDelete", tool_input={"id": "684f6925"})
        self.assertTrue(self.patrol(self.post("Agent", tool_response={"agentId": "a3"})), "排程刪掉後再派：要提醒重建")

    def test_other_crons_and_other_sessions_do_not_suppress(self):
        self.post("CronCreate", tool_input={"cron": "0 9 * * *", "prompt": "check the build"}, tool_response="Scheduled recurring job aaaa1111")
        self.assertTrue(self.patrol(self.post("Agent", tool_response={"agentId": "a1"})), "不是巡檢排程")
        self.post("CronCreate", tool_input={"prompt": "巡檢：列出"}, tool_response="Scheduled recurring job bbbb2222")
        self.assertTrue(self.patrol(self.post("Agent", sid="s2", tool_response={"agentId": "a9"})), "別場對話的排程不算")

    def test_stop_sync_uses_session_crons(self):
        self.post("CronCreate", tool_input={"prompt": "巡檢：列出"}, tool_response="Scheduled recurring job cccc3333")
        ug.patrol_sync({"session_id": "s1", "session_crons": []})
        self.assertTrue(self.patrol(self.post("Agent", tool_response={"agentId": "a1"})), "Stop 看到排程已經不在（過期或被刪）：恢復提醒")
        ug.patrol_sync({"session_id": "s1", "session_crons": [{"id": "dddd4444", "prompt": "巡檢：列出所有進行中的背景任務"}]})
        self.assertFalse(self.patrol(self.post("Agent", tool_response={"agentId": "a2"})), "Stop 看到排程在：不提醒")


class SubagentCompaction(unittest.TestCase):
    """0.23.0：agent 自己壓縮觸發的 SessionStart(compact) 不注入主對話的開工清單（anthropics/claude-code#91910）。"""

    def setUp(self):
        import datetime
        self.dt = datetime
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.main = self.tmp / "sess.jsonl"
        self.sub = self.tmp / "sess" / "subagents"
        self.sub.mkdir(parents=True)
        self.payload = {"hook_event_name": "SessionStart", "source": "compact", "session_id": "sess", "transcript_path": str(self.main)}

    def boundary(self, ago):
        ts = self.dt.datetime.fromtimestamp(time.time() - ago, self.dt.timezone.utc).isoformat().replace("+00:00", "Z")
        return json.dumps({"type": "system", "subtype": "compact_boundary", "timestamp": ts})

    def msg(self, model, tokens=1000):
        return json.dumps({"type": "assistant", "message": {"role": "assistant", "model": model, "usage": {"input_tokens": tokens},
                                                             "content": [{"type": "text", "text": "x"}]}})

    def test_main_blocked_on_tool_means_agent_is_compacting(self):
        call = json.dumps({"type": "assistant", "message": {"role": "assistant", "model": "claude-opus-5-5", "usage": {"input_tokens": 160000},
                                                             "content": [{"type": "tool_use", "id": "t1", "name": "Agent", "input": {}}]}})
        done = json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}})
        (self.sub / "agent-a1.jsonl").write_text(self.msg("claude-opus-5-5", 20000) + chr(10), encoding="utf-8")
        self.main.write_text(call + chr(10), encoding="utf-8")
        self.assertTrue(ug.compact_from_subagent(dict(self.payload, model="claude-opus-5-5")), "主對話在等前景 agent：不可能是它在壓縮")
        self.main.write_text(call + chr(10) + done + chr(10), encoding="utf-8")
        self.assertFalse(ug.compact_from_subagent(dict(self.payload, model="claude-opus-5-5")), "工具結果回來了、主對話比較滿：照舊注入")

    def test_context_estimate_counts_results_added_after_last_request(self):
        big = json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x", "content": "y" * 400000}]}})
        self.main.write_text(self.msg("claude-opus-5-5", 60000) + chr(10), encoding="utf-8")
        (self.sub / "agent-a1.jsonl").write_text(self.msg("claude-opus-5-5", 20000) + chr(10) + big + chr(10), encoding="utf-8")
        self.assertTrue(ug.compact_from_subagent(dict(self.payload, model="claude-opus-5-5")), "agent 最後一次請求很小，但之後加進來一大批工具結果")

    def test_same_model_decided_by_context_size(self):
        # 2026-11-11 實跑：主對話與 agent 同模型時 boundary 等 2 秒也沒落檔，改比最後一次請求的 context 大小
        self.main.write_text(self.msg("claude-opus-5-5", 60000) + chr(10), encoding="utf-8")
        (self.sub / "agent-a1.jsonl").write_text(self.msg("claude-opus-5-5", 165000) + chr(10), encoding="utf-8")
        self.assertTrue(ug.compact_from_subagent(dict(self.payload, model="claude-opus-5-5")))
        self.main.write_text(self.msg("claude-opus-5-5", 166000) + chr(10), encoding="utf-8")
        (self.sub / "agent-a1.jsonl").write_text(self.msg("claude-opus-5-5", 90000) + chr(10), encoding="utf-8")
        self.assertFalse(ug.compact_from_subagent(dict(self.payload, model="claude-opus-5-5")), "主對話比較滿：是主對話在壓縮")
        (self.sub / "agent-a1.jsonl").write_text(self.msg("claude-opus-5-5", 170000) + chr(10), encoding="utf-8")
        self.assertFalse(ug.compact_from_subagent(dict(self.payload, model="claude-opus-5-5")), "差不到一成：判不出來就照舊注入")

    def test_different_model_matching_active_agent_is_subagent(self):
        self.main.write_text(self.msg("claude-sonnet-5-5") + chr(10), encoding="utf-8")
        (self.sub / "agent-a1.jsonl").write_text(self.msg("claude-haiku-5-5") + chr(10), encoding="utf-8")
        self.assertTrue(ug.compact_from_subagent(dict(self.payload, model="claude-haiku-5-5")))
        self.assertFalse(ug.compact_from_subagent(dict(self.payload, model="claude-opus-5-5")), "模型對不上任何正在跑的 agent：不當證據")

    def test_same_model_decided_by_where_boundary_lands(self):
        self.main.write_text(self.msg("claude-opus-5-5") + chr(10), encoding="utf-8")
        (self.sub / "agent-a1.jsonl").write_text(self.msg("claude-opus-5-5") + chr(10) + self.boundary(0.3) + chr(10), encoding="utf-8")
        self.assertTrue(ug.compact_from_subagent(dict(self.payload, model="claude-opus-5-5")))
        self.main.write_text(self.msg("claude-opus-5-5") + chr(10) + self.boundary(0.3) + chr(10), encoding="utf-8")
        self.assertFalse(ug.compact_from_subagent(dict(self.payload, model="claude-opus-5-5")), "主對話自己剛壓縮：照舊注入")

    def test_no_active_agent_or_no_evidence_keeps_injecting(self):
        self.main.write_text(self.msg("claude-opus-5-5") + chr(10), encoding="utf-8")
        self.assertFalse(ug.compact_from_subagent(dict(self.payload, model="claude-haiku-5-5")), "沒有正在跑的 agent")
        (self.sub / "agent-a1.jsonl").write_text(self.msg("claude-opus-5-5") + chr(10) + self.boundary(600) + chr(10), encoding="utf-8")
        self.assertFalse(ug.compact_from_subagent(dict(self.payload, model="claude-opus-5-5")), "模型相同又沒有新的壓縮標記：判不出來就照舊")
        self.assertFalse(ug.compact_from_subagent({"source": "compact", "session_id": "none", "transcript_path": str(self.tmp / "x.jsonl")}))


class AutoTurnGuard(unittest.TestCase):
    """0.23.0：agent 報告／完成通知／排程觸發的那一輪——還在等背景工作就不查；都結束了用使用者最後打的那句當問題。"""
    AGENT = 'Another Claude session sent a message:\n<agent-message from="a1">報告：改好了嗎？是的，共 3 項。</agent-message>'
    ANS = "三個 agent 都交報告了，正在核對。" * 12 + "目前可用記憶體 1.8 GB。"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.t = self.tmp / "t.jsonl"
        self.old = (ug.SG_LOCAL, ug.STATE_DIR)
        ug.SG_LOCAL = str(self.tmp / "local.json")
        ug.STATE_DIR = str(self.tmp / "state")

    def tearDown(self):
        ug.SG_LOCAL, ug.STATE_DIR = self.old

    def run_guard(self, tasks=(), crons=()):
        return ug.source_guard({"transcript_path": str(self.t), "stop_hook_active": False,
                                "background_tasks": list(tasks), "session_crons": list(crons)})

    def test_progress_note_while_agents_running_is_not_blocked(self):
        transcript(self.t, [("user", "幫我查台灣現在的基本工資是多少？"), ("assistant", "先派 agent。"), ("user", self.AGENT), ("assistant", self.ANS)])
        self.assertIsNone(self.run_guard(tasks=[{"id": "x", "type": "subagent", "status": "running"}]))

    def test_final_answer_after_background_done_uses_last_human_question(self):
        transcript(self.t, [("user", "幫我查台灣現在的基本工資是多少？"), ("assistant", "先派 agent。"), ("user", self.AGENT), ("assistant", self.ANS)])
        out = self.run_guard()
        self.assertEqual(out["decision"], "block", "背景工作都結束＝這則是答案，使用者問的是問句")
        transcript(self.t, [("user", "都做，額度不用擔心"), ("assistant", "好。"), ("user", self.AGENT), ("assistant", self.ANS)])
        self.assertIsNone(self.run_guard(), "使用者最後打的不是問句：agent 報告裡的問號不算")

    def test_long_running_shell_or_monitor_does_not_disable_guard(self):
        transcript(self.t, [("user", "幫我查台灣現在的基本工資是多少？"), ("assistant", "先派 agent。"), ("user", self.AGENT), ("assistant", self.ANS)])
        self.assertEqual(self.run_guard(tasks=[{"id": "s", "type": "shell", "status": "running", "command": "npm run dev"}])["decision"], "block")

    def test_cron_prompt_and_notification_are_auto(self):
        cron = "巡檢：列出所有進行中的背景任務與 agent，逐一讀最新輸出"
        self.assertTrue(ug.sg_is_auto(cron + "；已結束的立刻處理", [{"prompt": cron}]))
        self.assertTrue(ug.sg_is_auto("<task-notification>\n<task-id>x</task-id>"))
        self.assertTrue(ug.sg_is_auto("[SYSTEM NOTIFICATION - NOT USER INPUT]\nThis is an automated"))
        self.assertFalse(ug.sg_is_auto("還有甚麼要做或優化的嗎?", [{"prompt": cron}]))
        transcript(self.t, [("user", "現在 5 小時用量是多少？"), ("assistant", "查了。"), ("user", cron), ("assistant", self.ANS)])
        self.assertEqual(ug.sg_last_human(str(self.t), [{"prompt": cron}]), "現在 5 小時用量是多少？")


class SubagentLangNudge(unittest.TestCase):
    """0.23.0：agent 的中途說明文字不是使用者的語言時，在它下一次工具呼叫後提醒一次。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.old = (ug.HOME, ug.CONFIG, ug.STATE_DIR, ug.SUB_LANG_STATE)
        ug.HOME = str(self.tmp / "home")
        ug.CONFIG = str(self.tmp / "home" / "nope.json")
        ug.STATE_DIR = str(self.tmp / "state")
        ug.SUB_LANG_STATE = str(self.tmp / "state" / "subagent-lang.json")
        (self.tmp / "home").mkdir()
        (self.tmp / "home" / "settings.json").write_text(json.dumps({"language": "chinese"}), encoding="utf-8")
        self.sub = self.tmp / "projects" / "slug" / "sess" / "subagents"
        self.sub.mkdir(parents=True)

    def tearDown(self):
        ug.HOME, ug.CONFIG, ug.STATE_DIR, ug.SUB_LANG_STATE = self.old

    def agent(self, aid, texts):
        rows = [{"type": "user", "message": {"role": "user", "content": "做事"}}]
        for x in texts:
            rows.append({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": x}, {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}})
        (self.sub / f"agent-{aid}.jsonl").write_text(chr(10).join(json.dumps(r, ensure_ascii=False) for r in rows) + chr(10), encoding="utf-8")

    def call(self, aid, agent_type="general-purpose"):
        return ug.subagent_lang_nudge({"hook_event_name": "PostToolUse", "tool_name": "Bash", "agent_id": aid, "agent_type": agent_type,
                                       "session_id": "sess", "cwd": str(self.tmp), "transcript_path": str(self.tmp / "projects" / "slug" / "sess.jsonl")})

    def test_english_mid_text_nudged_once(self):
        self.agent("e1", ["Now I will inspect the repository layout and then run the complete test suite."])
        msg = self.call("e1")
        self.assertIn("【語言（hook）】", msg)
        self.assertIn("chinese", msg)
        self.assertIsNone(self.call("e1"), "同一則文字不重複提醒")
        self.agent("e1", ["Now I will inspect the repository layout and then run the complete test suite.",
                          "我先看資料夾結構，再跑測試確認沒有壞掉。",
                          "Waiting for the type check to finish before I look at the remaining failures."])
        again = self.call("e1")
        self.assertIn("第 2 次提醒", again, "0.26.0：提醒後又寫回英文要再提醒（Stock-web opus agent 實例）")
        for i in range(3, ug.SUB_LANG_MAX + 3):
            self.agent("e1", [f"Round {i}: still writing my progress notes in English for some reason, sorry about that."])
            last = self.call("e1")
        self.assertIsNone(last, "超過上限就不再提醒")

    def test_chinese_or_short_or_code_text_not_nudged(self):
        self.agent("e2", ["我先看一下資料夾結構，再跑全套測試確認沒有壞。", "OK", "跑 `py -3 -m unittest discover -s tests` 確認全部通過，再看 git status 有沒有殘留。"])
        self.assertIsNone(self.call("e2"))

    def test_main_session_readonly_agent_and_other_language_skipped(self):
        self.agent("e3", ["Now I will inspect the repository layout and then run the complete test suite."])
        self.assertIsNone(self.call(""), "主對話沒有 agent_id")
        self.assertIsNone(self.call("e3", "Explore"))
        (self.tmp / "home" / "settings.json").write_text(json.dumps({"language": "english"}), encoding="utf-8")
        self.assertIsNone(self.call("e3"))

    def test_main_session_english_mid_text_nudged(self):
        # 0.39.0：主對話也查（使用者 2026-11-29：「現在不論是回答或是過程，又很常出現英文了，我要一律都繁體中文」）
        (self.tmp / "home" / "settings.json").write_text(json.dumps({"language": "繁體中文"}), encoding="utf-8")
        main = self.tmp / "projects" / "slug" / "sess.jsonl"
        def write(texts):
            rows = [{"type": "user", "message": {"role": "user", "content": "做事"}}] + [
                {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": x}, {"type": "tool_use", "name": "Bash", "input": {}}]}}
                for x in texts]
            main.write_text(chr(10).join(json.dumps(r, ensure_ascii=False) for r in rows) + chr(10), encoding="utf-8")
        write(["我先量一下現在的固定成本。", "Measured: the with condition writes about 14,600 more tokens to cache than without."])
        msg = self.call("")
        self.assertIn("【語言（hook）】", msg)
        self.assertIn("繁體中文", msg)
        self.assertIn("過程說明", msg, "主對話用主對話的說法")
        self.assertIsNone(self.call(""), "同一則不重複提醒")
        write(["量好了，固定成本少了三成。", "Release v0.37.0 has been tagged; GitHub is building the exe."])
        self.assertIn("第 2 次提醒", self.call(""))
        write(["全部改好了，測試都通過。引英文原文：「Mostly warn-only」意思：大多只警告不擋。"])
        self.assertIsNone(self.call(""), "中文為主、夾英文引文不算")


class SubagentReportGuard(unittest.TestCase):
    """0.22.0：agent 交報告（PreToolUse SubagentHandback）時核對，不合格退回一次。"""
    ZH = "已完成稽核，三個模組都改好並通過測試，細節如下。" * 6

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.old = (ug.HOME, ug.CONFIG, ug.STATE_DIR, ug.SUB_GUARD_STATE)
        ug.HOME = str(self.tmp / "home")
        ug.CONFIG = str(self.tmp / "home" / "nope.json")
        ug.STATE_DIR = str(self.tmp / "state")
        ug.SUB_GUARD_STATE = str(self.tmp / "state" / "subagent-guard.json")
        (self.tmp / "home").mkdir()
        (self.tmp / "home" / "settings.json").write_text(json.dumps({"language": "chinese"}), encoding="utf-8")
        self.proj = self.tmp / "projects" / "slug"
        self.mem = self.proj / "memory"
        (self.proj / "sess" / "subagents").mkdir(parents=True)
        self.cwd = self.tmp / "work"
        self.cwd.mkdir()

    def tearDown(self):
        ug.HOME, ug.CONFIG, ug.STATE_DIR, ug.SUB_GUARD_STATE = self.old

    def agent(self, aid, prompt, uses):
        rows = [{"type": "user", "message": {"role": "user", "content": prompt}}]
        for name, inp in uses:
            rows.append({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "name": name, "input": inp}]}})
        (self.proj / "sess" / "subagents" / f"agent-{aid}.jsonl").write_text(
            chr(10).join(json.dumps(r, ensure_ascii=False) for r in rows) + chr(10), encoding="utf-8")

    def call(self, aid, report, agent_type="general-purpose"):
        return ug.subagent_report_guard({"hook_event_name": "PreToolUse", "tool_name": "SubagentHandback", "tool_input": {"message": report},
                                         "agent_id": aid, "agent_type": agent_type, "session_id": "sess", "cwd": str(self.cwd),
                                         "transcript_path": str(self.proj / "sess.jsonl")})

    def reason(self, out):
        return out["hookSpecificOutput"]["permissionDecisionReason"]

    def test_clean_report_passes(self):
        self.agent("a1", "整理文件", [("Read", {"file_path": "x.md"})])
        self.assertIsNone(self.call("a1", self.ZH))

    def test_english_report_blocked_once_then_allowed(self):
        self.agent("a2", "do it", [])
        out = self.call("a2", "All three modules were refactored and every test passes; details follow below. " * 4)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("語言", self.reason(out))
        self.assertIsNone(self.call("a2", "Still English but the second attempt must go through. " * 4), "同一個 agent 只擋一次")

    def test_numbers_without_any_source_blocked_and_path_passes(self):
        self.agent("a3", "跑回測", [])
        rep = self.ZH + "年化報酬 35.0%、最大回檔 37.2%、勝率 61%。"
        self.assertIn("出處", self.reason(self.call("a3", rep)))
        self.agent("a4", "跑回測", [])
        self.assertIsNone(self.call("a4", rep + "出處 docs/backtest/2026-11-10-result.md 第 12 行。"))

    def test_web_without_web_quick_blocked(self):
        self.agent("a5", "查文件", [("mcp__exa__web_search_exa", {"query": "x"})])
        self.assertIn("web-quick.md", self.reason(self.call("a5", self.ZH)))
        self.agent("a6", "查文件", [("Read", {"file_path": "C:/u/.claude/claude-dev-system/rules/web-quick.md"}), ("WebSearch", {"query": "x"})])
        self.assertIsNone(self.call("a6", self.ZH))

    def test_memory_bodies_unread_blocked_unless_read_or_declared(self):
        self.mem.mkdir()
        (self.mem / "MEMORY.md").write_text("- [a](a.md) — b", encoding="utf-8")
        self.agent("a7", "改程式", [("Read", {"file_path": str(self.mem / "MEMORY.md")})])
        self.assertIn("長期記憶", self.reason(self.call("a7", self.ZH)))
        (self.mem / "a.md").write_text("內文", encoding="utf-8")
        self.agent("a8", "改程式", [("Read", {"file_path": str(self.mem / "a.md")})])
        self.assertIsNone(self.call("a8", self.ZH))
        self.agent("a9", "改程式", [])
        self.assertIsNone(self.call("a9", self.ZH + "記憶索引已看，無相關。"))
        (self.mem / "a.md").write_text("內文", encoding="utf-8")
        self.agent("a10", "改程式", [("Bash", {"command": 'cd "' + str(self.mem).replace(chr(92), "/") + '" && head -c 400 a.md'})])
        self.assertIsNone(self.call("a10", self.ZH), "先 cd 到記憶資料夾再用相對檔名讀也算讀過")
        self.agent("a11", "改程式", [])
        out = self.call("a11", self.ZH + "記憶索引已看，與本工作有關的三條沒有衝突。")
        self.assertIn("長期記憶", self.reason(out), "說有關卻沒讀內文，不可用一句話帶過")

    def test_commit_without_branch_in_prompt_blocked(self):
        self.agent("b1", "改完 commit", [("Bash", {"command": "git add a.py && git commit -m x -- a.py"})])
        self.assertIn("分支", self.reason(self.call("b1", self.ZH)))
        self.agent("b2", "改完 commit 到分支 main", [("Bash", {"command": "git commit -m x -- a.py"})])
        self.assertIsNone(self.call("b2", self.ZH))

    def test_skips_readonly_agents_missing_transcript_and_disabled(self):
        self.assertIsNone(self.call("c1", "All English report from the explore agent, long enough to trip the check. " * 3, "Explore"))
        self.assertIsNone(self.call("c2", self.ZH), "讀不到紀錄只查報告本身，中文報告放行")
        (self.cwd / ".claude").mkdir()
        (self.cwd / ".claude" / "dispatch-config.json").write_text(json.dumps({"subagentBrief": {"guard": False}}), encoding="utf-8")
        self.assertIsNone(self.call("c3", "English only report that would otherwise be blocked by the guard for sure. " * 3))
        self.assertIn("交報告", ug.subagent_brief({"cwd": str(self.tmp), "agent_type": "general-purpose"}))
        self.assertNotIn("不合格退回一次", ug.subagent_brief({"cwd": str(self.cwd), "agent_type": "general-purpose"}))

    def stop(self, aid, last, agent_type="general-purpose", active=False, meta=True):
        tp = self.proj / "sess" / "subagents" / f"agent-{aid}.jsonl"
        if meta and tp.exists():
            Path(str(tp)[:-6] + ".meta.json").write_text("{}", encoding="utf-8")
        return ug.subagent_stop_guard({"hook_event_name": "SubagentStop", "stop_hook_active": active, "agent_id": aid, "agent_type": agent_type,
                                       "session_id": "sess", "cwd": str(self.cwd), "transcript_path": str(self.proj / "sess.jsonl"),
                                       "agent_transcript_path": str(tp), "last_assistant_message": last})

    def test_stop_fallback_blocks_plain_text_report_once(self):
        en = "All three modules were refactored and every test passes; details follow below. " * 4
        self.agent("d1", "do it", [("Read", {"file_path": "x.md"})])
        out = self.stop("d1", en)
        self.assertEqual(out["decision"], "block")
        self.assertIn("最後一則訊息", out["reason"])
        self.assertIsNone(self.stop("d1", en), "同一個 agent 只擋一次")

    def test_stop_fallback_skips_handback_internal_forks_and_active(self):
        en = "All three modules were refactored and every test passes; details follow below. " * 4
        self.agent("d2", "do it", [("SubagentHandback", {"message": "x"})])
        self.assertIsNone(self.stop("d2", en), "已經用 SubagentHandback 交過，在那裡核對")
        self.agent("d3", "do it", [])
        self.assertIsNone(self.stop("d3", en, agent_type=""), "內部分支 agent_type 是空字串")
        self.assertIsNone(self.stop("d3", en, active=True))
        self.agent("d4", "do it", [])
        self.assertIsNone(self.stop("d4", en, meta=False), "沒有 .meta.json 的不是真的派出的 agent")
        self.assertIsNone(self.stop("d5", en), "紀錄檔不存在")

    def test_installer_registers_pretooluse_on_handback(self):
        sys.path.insert(0, str(REPO / "installer"))
        try:
            from cds import settings_ops
        finally:
            sys.path.pop(0)
        m = "SubagentHandback|WebSearch|Edit|Write|NotebookEdit|Bash|PowerShell"  # 0.59.0：動手前確認
        self.assertIn(("PreToolUse", m), settings_ops.HOOK_SPECS)
        s, _ = settings_ops.add_hooks({}, "py -3 x.py # claude-dev-system")
        self.assertEqual(s["hooks"]["PreToolUse"][0]["matcher"], m)
        self.assertIn(("SubagentStop", None), settings_ops.HOOK_SPECS)


class RecoGuard(unittest.TestCase):
    """0.19.0：建議沒標已查證／未查證要退回；「不含待查證事實」不能蓋過研究結論。"""
    LONG = "說明" * 120
    ASK = "你建議怎麼做？"

    def test_descriptive_or_negated_mentions_are_not_recommendations(self):
        # 0.24.0：敘述句、否定句裡的「建議」不算提建議
        for text in ("主對話的壓縮計數被加到 3，會誤建議你開新對話。", "壓縮滿 3 次 hook 會建議開新對話。", "這個做法不建議改。", "系統的建議方向已寫在文件。"):
            self.assertIsNone(ug.sg_reco_judge(self.LONG + text, self.ASK), text)
        for text in ("我建議先修第 1 項。", "建議你改用新的指令。", "我會建議把門檻調低。", "方案 1：加一個檢查。"):
            self.assertEqual(ug.sg_reco_judge(self.LONG + text, self.ASK), "提出了建議／方案", text)

    def test_reco_needs_verification_labels(self):
        self.assertIsNotNone(ug.sg_reco_judge(self.LONG + "我的建議：改用時間序列動能、市況切換模型。", self.ASK))
        self.assertIsNone(ug.sg_reco_judge(self.LONG + "我的建議：改用時間序列動能（已查證：MOP 2012）、市況切換模型（未查證）。", self.ASK))
        self.assertIsNone(ug.sg_reco_judge(self.LONG + "已推送部署，測試全過。", self.ASK))
        self.assertIsNone(ug.sg_reco_judge(self.LONG + "我的建議```code```", self.ASK), "程式工作不擋")

    def test_skip_mark_not_for_research_claims(self):
        q = "這樣有用嗎？"
        self.assertIsNotNone(ug.sg_judge(q, self.LONG + "研究顯示年化多 2.5%。〔不含待查證事實〕"))
        self.assertIsNotNone(ug.sg_judge(q, self.LONG + "2008 年跌了 32%。〔不含待查證事實〕"))
        self.assertIsNone(ug.sg_judge(q, self.LONG + "我算的：多 2.5%。〔不含待查證事實〕"))
        self.assertIsNone(ug.sg_judge(q, self.LONG + "研究顯示多 2.5%。來源：https://x.y"))

    def test_reco_only_when_user_asks_for_advice(self):
        # 0.33.0：log 裡被退回的「還在跑嗎」「同意」「送出了，你確認看看」都不是在問建議
        ans = self.LONG + "方案 1：加一個檢查。下一輪改用新門檻。"
        for q in ("還在跑嗎?還是跑完了?", "同意", "送出了，你確認看看", "Oracle API 金鑰是幹嘛的?", "可以繼續做待辦", None):
            self.assertIsNone(ug.sg_reco_judge(ans, q), q)
        for q in ("你是否建議做?或是怎麼做來整合進該專案。", "哪個方法比較好？", "該不該換成新的？"):
            self.assertIsNotNone(ug.sg_reco_judge(ans, q), q)

    def test_injected_blocks_are_not_the_users_words(self):
        q = "<browser_instruction># Claude in Chrome 要不要 建議 如何?" + chr(10) + "</browser_instruction>同意"
        self.assertEqual(ug.sg_clean_prompt(q), "同意")
        self.assertIsNone(ug.sg_reco_judge(self.LONG + "方案 1：加一個檢查。", q))
        self.assertTrue(ug.sg_is_auto("This session is being continued from a previous conversation that ran out of context."))



class RecoNudgeAndWebSearch(unittest.TestCase):
    """0.33.0：問建議時先提醒格式（20 分鐘一次）；沒用過 websearch.py 就呼叫 WebSearch → 擋一次。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self._saved = (ug.STATE_DIR, ug.PA_STATE, ug.SG_LOCAL)
        ug.STATE_DIR = str(self.tmp / "state")
        ug.PA_STATE = str(self.tmp / "state" / "project-auto.json")
        ug.SG_LOCAL = str(self.tmp / "none.json")
        self.script = self.tmp / "websearch.py"
        self.script.write_text("#", encoding="utf-8")
        self.addCleanup(self.restore)

    def restore(self):
        ug.STATE_DIR, ug.PA_STATE, ug.SG_LOCAL = self._saved

    def test_nudge_every_question_asks_for_draft_check(self):
        # 0.34.0：每題都提醒（不節流），要求草稿先跑 answer-check.py
        self.assertIsNone(ug.reco_prompt_msg({"prompt": "把報告整理成三段", "session_id": "s"}))
        m = ug.reco_prompt_msg({"prompt": "你建議怎麼做？", "session_id": "s"})
        self.assertIn("answer-check.py", m)
        self.assertIn("已查證", m)
        self.assertIsNotNone(ug.reco_prompt_msg({"prompt": "哪個方法好？", "session_id": "s"}), "同一場對話下一題照樣提醒")
        q = ug.reco_prompt_msg({"prompt": "台北 101 幾公尺？", "session_id": "s"})
        self.assertIn("answer-check.py", q)
        self.assertNotIn("已查證", q, "只問事實不提建議格式")
        self.assertIsNone(ug.reco_prompt_msg({"prompt": "<task-notification>done?</task-notification>", "session_id": "s"}))

    def test_nudge_narrowed_to_facts_and_advice(self):
        # 0.34.1：一般問句、交代工作的指令、巡檢排程、skill 展開都不提醒
        for q in ("現在進度到哪了?", "所以你這次改成怎樣?", "幫我優化這個方案", "巡檢：列出所有進行中的背景任務，逐一讀最新輸出？",
                  "Base directory for this skill: x 多少？", "這是什麼意思?"):
            self.assertIsNone(ug.reco_prompt_msg({"prompt": q, "session_id": "s"}), q)
        for q in ("台北 101 幾公尺？", "門票多少錢?", "幾點開門?", "哪一年開始支援?", "你建議用哪個？", "值不值得買?"):
            self.assertIsNotNone(ug.reco_prompt_msg({"prompt": q, "session_id": "s"}), q)

    def test_stop_format_guard_never_blocks_and_feedback_is_silent_next_turn(self):
        ug.defer_feedback({"session_id": "s"}, {"reason": "【建議守門（hook）】這則回覆提出了建議／方案，但沒有標。其餘"}, now=100)
        st = ug._pa_load()
        m = ug.deferred_feedback_msg({"session_id": "s"}, st, now=200)
        self.assertIn("上一則回覆提出了建議", m)
        self.assertIn("不要回頭補", m)
        self.assertIsNone(ug.deferred_feedback_msg({"session_id": "s"}, st, now=300), "只提醒一次")
        ug.defer_feedback({"session_id": "s"}, {"reason": "x。"}, now=0)
        self.assertIsNone(ug.deferred_feedback_msg({"session_id": "s"}, ug._pa_load(), now=ug.FB_KEEP_SEC + 1), "太舊的不提")

    def test_websearch_denied_once_then_allowed(self):
        p = {"tool_name": "WebSearch", "session_id": "s"}
        out = ug.websearch_guard(p, script=str(self.script))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("websearch.py", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIsNone(ug.websearch_guard(p, script=str(self.script)), "第二次放行")

    def test_websearch_allowed_after_script_used_or_not_installed(self):
        ug.tool_reminders({"tool_name": "Bash", "session_id": "s2", "tool_input": {"command": "py -3 ~/x/websearch.py search q"}})
        self.assertIsNone(ug.websearch_guard({"tool_name": "WebSearch", "session_id": "s2"}, script=str(self.script)))
        self.assertIsNone(ug.websearch_guard({"tool_name": "WebSearch", "session_id": "s3"}, script=str(self.tmp / "nope.py")))
        self.assertIsNone(ug.websearch_guard({"tool_name": "WebFetch", "session_id": "s4"}, script=str(self.script)))


class AnswerCheck(unittest.TestCase):
    """0.34.0：回答送出前的草稿檢查，與 Stop 守門同一套規則。"""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("answer_check", REPO / "tools" / "answer-check.py")
        cls.ac = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.ac)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # 不可讀到真實的 websearch 存檔與對話紀錄：main() 沒給 --transcript 會抓目前資料夾最新的 .jsonl（跑測試的那場 Claude 對話），結果隨環境變
        old_ws = self.ac.WS_DIR
        self.ac.WS_DIR = str(self.tmp / "ws")
        self.addCleanup(setattr, self.ac, "WS_DIR", old_ws)

    def run_file(self, text, prompt=None, transcript=None, extra=()):
        """transcript=None：不查網址出處（只測守門規則）；給路徑：用那份假對話紀錄查出處。extra＝其他參數（例如 --excerpt）。"""
        f = self.tmp / "d.md"
        f.write_text(text, encoding="utf-8")
        prov = ["--transcript", str(transcript)] if transcript else ["--no-provenance"]
        return self.ac.main(["--file", str(f)] + (["--prompt", prompt] if prompt else []) + prov + list(extra))

    def test_main_provenance_uses_given_transcript(self):
        # 2026-11-29：test_same_rules_as_stop_guard 在全套測試偶發失敗——main() 讀到真實對話紀錄；改成明確給紀錄
        ans = "說明" * 120 + "我建議先改門檻〔已查證〕（[來源](https://x.y/a)），2024 年漲了 30%（[來源](https://x.y/a)）。"
        tp = self.tmp / "t.jsonl"
        tp.write_text(json.dumps({"type": "user", "message": {"content": "你建議怎麼做？"}}), encoding="utf-8")
        self.assertEqual(self.run_file(ans, "你建議怎麼做？", transcript=tp), 1, "對話沒看過的網址要擋")
        tp.write_text(tp.read_text(encoding="utf-8") + chr(10) + json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "https://x.y/a"}]}}), encoding="utf-8")
        self.assertEqual(self.run_file(ans, "你建議怎麼做？", transcript=tp), 0, "看過就放行")

    def test_seen_url_with_embedded_url(self):
        # 2026-11-29：_norm_blob 原本把對話紀錄裡所有 https:// 刪掉，網址參數裡夾的 https:// 也被刪，比對不到而誤判「沒看過」
        seen = self.ac._norm_blob('{"content": "見 https:\\/\\/edgeone.ai\\/register?s_url=https:\\/\\/console.example-cloud.com\\/x 與 https://www.b.news-site.tw/p"}')
        self.assertEqual(self.ac.unseen_urls("（[來源](https://edgeone.ai/register?s_url=https://console.example-cloud.com/x)）"
                                             "（[來源](http://b.news-site.tw/p/)）（[來源](https://c.news-site.tw/no)）", seen),
                         ["https://c.news-site.tw/no"])

    def test_same_rules_as_stop_guard(self):
        long = "說明" * 120
        self.assertEqual(self.run_file(long + "我建議先改門檻，2024 年漲了 30%。", "你建議怎麼做？"), 1)
        self.assertEqual(len(self.ac.check(long + "我建議先改門檻，2024 年漲了 30%。", None, ug)), 2, "沒給問題就兩項都查")
        self.assertEqual(self.run_file(long + "我建議先改門檻〔已查證〕（[來源](https://x.y)），2024 年漲了 30%（[來源](https://x.y)）。", "你建議怎麼做？"), 0)
        self.assertEqual(self.run_file(long + "方案 1：加檢查，30%。", "同意"), 0, "不是問句也不是問建議：照守門規則放行")
        self.assertEqual(self.ac.main(["--file", str(self.tmp / "none.md")]), 2)

    def test_excerpt_mode_checks_short_key_sentences(self):
        # 0.40.0：只貼關鍵句（使用者 2026-11-30「好，先做第 1 項並跑評測」）；摘錄很短，不能因為「回答太短」就放行
        short = "我建議先改門檻，2024 年漲了 30%。"
        self.assertEqual(self.ac.check(short, "你建議怎麼做？", ug), [], "整份模式：太短照舊放行")
        self.assertEqual(len(self.ac.check(short, "你建議怎麼做？", ug, excerpt=True)), 2, "摘錄模式：兩項都要擋")
        self.assertEqual(ug.SG_MIN_ANSWER, 200, "共用的模組常數要還原")
        ok = "我建議先改門檻〔已查證〕（[來源](https://x.y)），2024 年漲了 30%（[來源](https://x.y)）。"
        self.assertEqual(self.ac.check(ok, "你建議怎麼做？", ug, excerpt=True), [])
        self.assertEqual(self.run_file(short, "你建議怎麼做？", extra=["--excerpt"]), 1)
        self.assertIn("--excerpt", ug.CHECK_CMD, "hook 提示要用摘錄模式")

    def test_own_draft_and_files_do_not_count_as_seen(self):
        # 0.74.0：草稿從標準輸入給、或寫成檔案時，裡面的網址是 Claude 自己寫的，不算打開過
        tp = self.tmp / "own.jsonl"
        use = lambda i, name, **inp: {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}}  # noqa: E731
        res = lambda i, text: {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": text}]}}  # noqa: E731
        rows = [use("a", "Bash", command="python3 gate.py draft - <<'EOF'\nhttps://m1.site.tw/a\nEOF"), res("a", "沒打開過 https://m1.site.tw/a"),
                use("b", "Write", file_path="d.md", content="https://m2.site.tw/b"), res("b", "ok"),
                use("c", "Bash", command="python3 websearch.py fetch https://m3.site.tw/c"), res("c", "內文 https://m4.site.tw/d")]
        tp.write_text(chr(10).join(json.dumps(r) for r in rows), encoding="utf-8")
        old = self.ac.WS_DIR
        self.ac.WS_DIR = str(self.tmp / "ws")
        try:
            seen = self.ac.seen_text(str(tp))
        finally:
            self.ac.WS_DIR = old
        self.assertEqual([f"m{i}" in seen for i in (1, 2, 3, 4)], [False, False, True, True])

    def test_source_links_must_have_been_seen_this_session(self):
        # 0.35.0：參考 GroundCheck——來源連結要這場對話真的搜到或打開過；Claude 自己寫過的不算
        tp = self.tmp / "t.jsonl"
        rows = [{"type": "user", "message": {"content": "門票多少錢？"}},
                {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "fetch https://a.news-site.tw/price"}}]}},
                {"type": "user", "message": {"content": [{"type": "tool_result", "content": "見 https://www.b.news-site.tw/x/"}]}},
                {"type": "assistant", "message": {"content": [{"type": "text", "text": "參考 https://c.news-site.tw/made-up"}]}}]
        tp.write_text(chr(10).join(json.dumps(r) for r in rows), encoding="utf-8")
        old = self.ac.WS_DIR
        self.ac.WS_DIR = str(self.tmp / "ws")
        try:
            seen = self.ac.seen_text(str(tp))
        finally:
            self.ac.WS_DIR = old
        ans = "票價 300 元（[來源](https://a.news-site.tw/price)），另見（[來源](http://b.news-site.tw/x)）、（[來源](https://c.news-site.tw/made-up)）。來源：https://d.news-site.tw/q。設定頁 https://claude.ai/settings 不查；[README](https://github.com/x/fake#tuning) 文字不是來源也要查；[本機](http://localhost:3000/a)、[範例](https://www.example.com/x) 跳過"
        self.assertEqual(self.ac.unseen_urls(ans, seen), ["https://c.news-site.tw/made-up", "https://d.news-site.tw/q", "https://github.com/x/fake#tuning"])
        issues = self.ac.check("說明" * 120 + ans, "門票多少錢？", ug, seen=seen)
        self.assertEqual(len(issues), 3, issues)
        self.assertTrue(all("沒有搜到或打開過" in i for i in issues))

    def test_stdin_and_transcript_lookup(self):
        import io as _io
        old_stdin = sys.stdin
        sys.stdin = _io.StringIO("說明" * 120 + "門票 300 元。")
        try:
            self.assertEqual(self.ac.main(["--prompt", "門票多少錢？", "--no-provenance"]), 1, "標準輸入讀草稿")
        finally:
            sys.stdin = old_stdin
        home = self.tmp / "home"
        proj = home / ".claude" / "projects" / "c--work-my-app"
        proj.mkdir(parents=True)
        (proj / "a.jsonl").write_text("{}", encoding="utf-8")
        old_eu = self.ac.os.path.expanduser
        self.ac.os.path.expanduser = lambda p: str(home) + p[1:] if p.startswith("~") else p
        try:
            self.assertEqual(self.ac.find_transcript("C:/work/my.app" if os.name == "nt" else "/c/work/my.app") is not None, os.name == "nt")
        finally:
            self.ac.os.path.expanduser = old_eu


if __name__ == "__main__":
    unittest.main()
