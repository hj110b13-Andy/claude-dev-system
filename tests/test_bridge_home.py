"""0.75.0 bridge-home 自動換新對話（tools/bridge_home.py）。使用者 12/24：「先手動換一次」→「要，重置後再做」（閒置且超過 15 萬 token 才換）。
不開真的 claude：程序操作換成假的，對話紀錄自己寫。Windows 的 taskkill、PowerShell 查程序、--resume 接遠端對話只能在電腦上實測。"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import bridge_home as bh  # noqa: E402

OLD = "11111111-aaaa-4bbb-8ccc-000000000001"
NEW = "22222222-aaaa-4bbb-8ccc-000000000002"


def ts(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))


def asst(t, ctx, text="好了。", stop="end_turn", tools=None):
    content = ([{"type": "text", "text": text}] if text else []) + (tools or [])
    return {"type": "assistant", "timestamp": ts(t), "message": {"model": "claude-opus-5-5", "stop_reason": stop, "content": content,
            "usage": {"input_tokens": 2, "cache_read_input_tokens": ctx - 2, "cache_creation_input_tokens": 0}}}


def user(t, text):
    return {"type": "user", "timestamp": ts(t), "message": {"role": "user", "content": text}}


def result(t, tid, text="ok"):
    return {"type": "user", "timestamp": ts(t), "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "claude"
        self.cwd = self.root / "bridge-home"
        self.cwd.mkdir()
        env = {"CLAUDE_CONFIG_DIR": str(self.home), "CDS_BRIDGE_HOME_DIR": str(self.cwd), "CDS_BRIDGE_SWAP": "", "CDS_BRIDGE_HOME": "1"}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        self.pdir = Path(bh.project_dir(str(self.cwd)))
        self.pdir.mkdir(parents=True)
        self.now = time.time()

    def write(self, sid, rows, age=600):
        p = self.pdir / f"{sid}.jsonl"
        rows = [{"type": "bridge-session", "bridgeSessionId": "cse_" + sid[:4]}] + rows
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        os.utime(p, (self.now - age, self.now - age))
        return str(p)

    def handoff(self, age=0):
        p = self.cwd / "HANDOFF.md"
        p.write_text("# 交接\n" + "做了什麼、沒做完什麼、下一步。\n" * 20, encoding="utf-8")
        os.utime(p, (time.time() - age, time.time() - age))

    def ready(self, at=None):
        self.handoff()
        with mock.patch("sys.stdout"):
            self.assertEqual(bh.cmd_ready(str(self.cwd)), 0)
        if at is not None:
            mk = json.loads(Path(bh.marker_path()).read_text(encoding="utf-8"))
            mk["at"] = at
            Path(bh.marker_path()).write_text(json.dumps(mk), encoding="utf-8")

    def big(self, sid=OLD, last_text="好了。", age=600, extra=()):
        t = self.now - 3600
        return self.write(sid, [user(t, "<channel source=\"bridge\" id=\"5\">hi</channel>"), asst(t + 10, 40000, "接手了。"),
                                user(t + 100, "做事"), asst(t + 200, 170000, last_text), *extra], age)

    def why(self, sid=OLD, usage=None, st=None, week=None):
        st = st if st is not None else {"current": sid}
        cfg = bh.load_cfg(str(self.cwd))
        info = bh.scan(str(self.pdir / f"{sid}.jsonl"), self.now, cfg["bgHoldMinutes"] * 60)
        return bh.blockers(cfg, st, info, str(self.cwd), self.now, usage, week)

    def usage_file(self, five=10, seven=99, reset_in=86400):
        p = Path(bh.state_dir()) / "usage.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        at = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + reset_in))
        p.write_text(json.dumps({"five_hour_pct": five, "five_hour_resets_at": at, "seven_day_pct": seven, "seven_day_resets_at": at}),
                     encoding="utf-8")


class Conditions(Base):
    def test_ready_idle_big_session_can_swap(self):
        self.big()
        self.ready()
        self.assertEqual(self.why(), [])

    def test_below_threshold(self):
        t = self.now - 3600
        self.write(OLD, [user(t, "x"), asst(t + 10, 120000)])
        self.ready()
        self.assertTrue(any("還沒到門檻" in w for w in self.why()))

    def test_threshold_from_config_and_can_be_turned_off(self):
        self.big()
        self.ready()
        cfgd = self.home / "claude-dev-system" / "config"
        cfgd.mkdir(parents=True)
        (cfgd / "dispatch-config.json").write_text(json.dumps({"bridgeSwap": {"contextK": 200}}), encoding="utf-8")
        self.assertTrue(any("還沒到門檻 200,000" in w for w in self.why()))
        (cfgd / "dispatch-config.json").write_text(json.dumps({"bridgeSwap": {"enabled": False}}), encoding="utf-8")
        self.assertTrue(any("已關閉" in w for w in self.why()))
        (cfgd / "dispatch-config.json").write_text("{}", encoding="utf-8")
        with mock.patch.dict(os.environ, {"CDS_BRIDGE_SWAP": "0"}):
            self.assertTrue(any("已關閉" in w for w in self.why()))

    def test_no_handoff_no_swap(self):
        self.big()
        self.assertTrue(any("交接還沒寫好" in w for w in self.why()))
        self.ready()
        (self.cwd / "HANDOFF.md").write_text("短", encoding="utf-8")
        self.assertTrue(any("HANDOFF.md 不在或太短" in w for w in self.why()))

    def test_new_input_after_ready_makes_handoff_stale(self):
        self.big()
        self.ready(at=self.now - 3600 + 150)  # 最後一則輸入在 +100… 再加一則在 +300
        t = self.now - 3600
        self.big(extra=[user(t + 300, "<channel source=\"bridge\" id=\"9\">新訊息</channel>"), asst(t + 310, 171000)])
        self.assertTrue(any("又有新的輸入" in w for w in self.why()))

    def test_stop_hook_feedback_and_tool_results_are_not_new_input(self):
        t = self.now - 3600
        self.write(OLD, [asst(t - 9, 40000), user(t, "做事"), asst(t + 5, 170000, "", "tool_use", [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}]),
                         result(t + 6, "t1"), user(t + 7, "Stop hook feedback:\n【交接後換新對話（hook）】…"), asst(t + 8, 171000)])
        self.ready(at=t + 1)
        self.assertEqual(self.why(), [])

    def test_recent_activity_is_not_idle(self):
        self.big(age=60)
        self.ready()
        self.assertTrue(any("分鐘內有動" in w for w in self.why()))

    def test_waiting_on_tool_or_unanswered_input(self):
        t = self.now - 3600
        self.write(OLD, [user(t, "做事"), asst(t + 5, 170000, "", "tool_use", [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}])])
        self.ready()
        self.assertTrue(any("還沒回答完" in w for w in self.why()))
        self.write(OLD, [user(t, "做事"), asst(t + 5, 170000), user(t + 9, "再做一件")])
        self.ready()
        self.assertTrue(any("還沒回答完" in w for w in self.why()))

    def test_background_task_running_blocks(self):
        t = self.now - 1800
        bg = [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "sleep 999", "run_in_background": True}}]
        rows = [asst(t - 9, 40000), user(t, "做事"), asst(t + 5, 170000, "", "tool_use", bg), result(t + 6, "t1", "Command running in background with ID: b77x"),
                asst(t + 7, 171000, "背景在跑。")]
        self.write(OLD, rows)
        self.ready()
        self.assertTrue(any("背景工作" in w for w in self.why()))
        done = user(t + 60, "<task-notification>\n<task-id>b77x</task-id>\n<status>completed</status>\n</task-notification>")
        self.write(OLD, rows + [done, asst(t + 61, 172000, "背景做完了。")])
        self.ready()
        self.assertEqual(self.why(), [])

    def test_question_to_andy_blocks(self):
        self.big(last_text="要我現在推上去嗎？")
        self.ready()
        self.assertTrue(any("問句" in w for w in self.why()))
        self.big(last_text="**要不要先等？**")
        self.assertTrue(any("問句" in w for w in self.why()))

    def test_usage_too_high(self):
        self.big()
        self.ready()
        self.assertTrue(any("5 小時用量" in w for w in self.why(usage=95)))
        self.assertEqual(self.why(usage=50), [])

    def test_week_usage_too_high(self):
        """0.75.1：12/24 自動換時 7 天用量 99%，只看 5 小時沒擋到。"""
        self.big()
        self.ready()
        self.assertTrue(any("7 天用量" in w for w in self.why(usage=50, week=95)))
        self.assertEqual(self.why(usage=50, week=89), [])
        self.usage_file(five=10, seven=99)
        self.assertEqual((bh.usage_pct(), bh.usage_pct("seven_day")), (10.0, 99.0))
        self.usage_file(five=10, seven=99, reset_in=-60)
        self.assertIsNone(bh.usage_pct("seven_day"), "重置時間已過的舊數字不算")

    def test_week_threshold_from_config(self):
        self.big()
        self.ready()
        d = self.home / "claude-dev-system" / "config"
        d.mkdir(parents=True)
        (d / "dispatch-config.json").write_text(json.dumps({"bridgeSwap": {"maxWeekUsagePct": 98}}), encoding="utf-8")
        self.assertEqual(self.why(week=95), [])
        self.assertTrue(any("7 天用量" in w for w in self.why(week=98)))

    def test_no_flapping(self):
        self.big()
        self.ready()
        st = {"current": OLD, "swaps": [{"at": self.now - 3600}]}
        self.assertTrue(any("小時" in w for w in self.why(st=st)))
        st = {"current": OLD, "swaps": [{"at": self.now - 7 * 3600 - i} for i in range(3)]}
        self.assertTrue(any("24 小時內已換" in w for w in self.why(st=st)))
        st = {"current": OLD, "last_fail_at": self.now - 3600}
        self.assertTrue(any("換失敗" in w for w in self.why(st=st)))
        st = {"current": OLD, "first_ctx": 140000}  # 新對話一開始就很大：沒長到 +5 萬不換，免得一直換
        self.assertTrue(any("開頭沒多多少" in w for w in self.why(st=st)))

    def test_after_compaction_size_unknown(self):
        self.big(extra=[{"type": "system", "subtype": "compact_boundary"}])
        self.ready()
        self.assertTrue(any("壓縮" in w for w in self.why()))

    def test_synthetic_limit_message_is_ignored(self):
        lim = asst(self.now - 100, 0, "You've hit your limit")
        lim["message"]["model"] = "<synthetic>"
        self.big(extra=[lim])
        self.ready()
        self.assertEqual(self.why(), [])


class Ready(Base):
    def test_ready_needs_fresh_long_handoff(self):
        with mock.patch("sys.stdout"):
            self.assertEqual(bh.cmd_ready(str(self.cwd)), 1)
            (self.cwd / "HANDOFF.md").write_text("短", encoding="utf-8")
            self.assertEqual(bh.cmd_ready(str(self.cwd)), 1)
            self.handoff(age=3600)
            self.assertEqual(bh.cmd_ready(str(self.cwd)), 1)
            self.handoff()
            self.assertEqual(bh.cmd_ready(str(self.cwd)), 0)
        self.assertTrue(json.loads(Path(bh.marker_path()).read_text(encoding="utf-8"))["at"] > 0)


class Hook(Base):
    def payload(self, **kw):
        return {"transcript_path": str(self.pdir / f"{OLD}.jsonl"), "cwd": str(self.cwd), "session_id": OLD, **kw}

    def test_asks_for_handoff_once(self):
        self.big()
        why = bh.handoff_reason(self.payload(), self.now)
        self.assertIn("【交接後換新對話（hook）】", why)
        self.assertIn("HANDOFF.md", why)
        self.assertIn("bridge_home.py", why)
        self.assertIn("不要自己關掉或開新對話", why)
        self.assertIsNone(bh.handoff_reason(self.payload(), self.now + 60), "30 分鐘內不再問")
        self.assertIsNone(bh.handoff_reason(self.payload(stop_hook_active=True), self.now + 3600))

    def test_not_outside_bridge_home_or_when_not_needed(self):
        self.big()
        with mock.patch.dict(os.environ, {"CDS_BRIDGE_HOME": ""}):
            self.assertIsNone(bh.handoff_reason(self.payload(), self.now))
        self.ready()
        self.assertIsNone(bh.handoff_reason(self.payload(), self.now), "交接已經寫好")
        os.remove(bh.marker_path())
        self.big(last_text="要我推上去嗎？")
        self.assertIsNone(bh.handoff_reason(self.payload(), self.now), "在等 Andy 回答")
        t = self.now - 3600
        self.write(OLD, [user(t, "x"), asst(t + 1, 90000)])
        self.assertIsNone(bh.handoff_reason(self.payload(), self.now), "還沒到門檻")

    def test_no_handoff_ask_when_week_usage_full(self):
        """0.75.1：7 天用量快滿時不會換（可能好幾天），不請它寫交接。"""
        self.big()
        self.usage_file(seven=99)
        self.assertIsNone(bh.handoff_reason(self.payload(), self.now))
        self.usage_file(seven=50)
        self.assertIn("交接後換新對話", bh.handoff_reason(self.payload(), self.now))

    def test_usage_guard_stop_blocks_only_in_bridge_home(self):
        self.big()
        script = REPO / "hooks" / "usage_guard.py"
        pl = json.dumps({"hook_event_name": "Stop", **self.payload()})
        base = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_CODE")}
        base.update(CLAUDE_CONFIG_DIR=str(self.home), CDS_GATE_OFF="1", CDS_HOOK_TEST="1", CDS_BRIDGE_STATUS="0")
        out = subprocess.run([sys.executable, str(script)], input=pl, capture_output=True, text=True, encoding="utf-8", timeout=120,
                             env={**base, "CDS_BRIDGE_HOME": "1"}).stdout
        d = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(d["decision"], "block")
        self.assertIn("交接後換新對話", d["reason"])
        os.remove(bh.state_path())
        out = subprocess.run([sys.executable, str(script)], input=pl, capture_output=True, text=True, encoding="utf-8", timeout=120,
                             env={**base, "CDS_BRIDGE_HOME": ""}).stdout
        self.assertNotIn("交接後換新對話", out)


class FakeProc:
    n = 100

    def __init__(self, args, on_start=None):
        FakeProc.n += 1
        self.pid, self.args, self.code = FakeProc.n, args, None
        if on_start:
            on_start(self)

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        return self.code


class FakeOps:
    def __init__(self, test, new_ok=True, new_dies=False, resume_dies=False, fresh_dies=False, on_sleep=None):
        self.t, self.test, self.new_ok, self.new_dies = test.now, test, new_ok, new_dies
        self.resume_dies, self.fresh_dies, self.on_sleep = resume_dies, fresh_dies, on_sleep
        self.spawned, self.killed, self.notes, self.alive = [], [], [], []

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s
        if self.on_sleep:
            self.on_sleep(self)

    def spawn(self, args, cwd, env):
        self.test.assertEqual(env["CDS_BRIDGE_HOME"], "1")
        p = FakeProc(args)
        self.spawned.append(p)
        self.alive.append(p)
        if ("--resume" in args and self.resume_dies) or (args[1:] == Swap.EXTRA and self.fresh_dies):
            p.code = 1  # 接不回那場／開不起來：馬上出錯結束
            self.alive.remove(p)
        if bh.PROMPT in args:
            if self.new_dies:
                p.code = 1
            elif self.new_ok:  # 新對話開起來、回了第一句
                self.test.write(NEW, [user(self.t, bh.PROMPT), asst(self.t + 2, 46000, "已接手。")], age=0)
                os.utime(self.test.pdir / f"{NEW}.jsonl", (self.t + 2, self.t + 2))
        return p

    def kill_tree(self, pid):
        self.killed.append(pid)
        for p in self.alive:
            if p.pid == pid:
                p.code = -9
        self.alive = [p for p in self.alive if p.pid != pid]

    def instances(self, name):
        return [p.pid for p in self.alive]

    def notify(self, text, kind):
        self.notes.append((kind, text))


class Swap(Base):
    EXTRA = ["--remote-control", "bridge-home", "--channels", "plugin:bridge@cds-local", "--permission-mode", "auto"]

    def sup(self, ops):
        bh.save_state({"current": OLD, "first_ctx": 40000})
        s = bh.Supervisor(self.EXTRA, str(self.cwd), ops, claude="claude")
        s.start()
        return s

    def test_starts_by_resuming_recorded_session(self):
        self.big()
        ops = FakeOps(self)
        self.sup(ops)
        self.assertEqual(ops.spawned[0].args, ["claude", "--resume", OLD] + self.EXTRA)

    def test_first_run_without_record_continues_and_adopts(self):
        self.big()
        ops = FakeOps(self)
        s = bh.Supervisor(self.EXTRA, str(self.cwd), ops, claude="claude")
        s.start()
        self.assertEqual(ops.spawned[0].args, ["claude", "--continue"] + self.EXTRA)
        ops.t += 60
        s.tick()
        self.assertEqual(bh.load_state()["current"], OLD)

    def test_swap_success(self):
        self.big()
        self.ready()
        Path(bh.last_id_path()).write_text("500", encoding="utf-8")
        ops = FakeOps(self)
        s = self.sup(ops)
        old_pid = ops.spawned[0].pid
        real_stop = s._stop_all

        def stop_and_message_arrives():  # 檢查完到關掉之間收訊外掛又讀了一則：要改回去，讓新的那場補收
            Path(bh.last_id_path()).write_text("501", encoding="utf-8")
            real_stop()
        s._stop_all = stop_and_message_arrives
        self.assertTrue(s.tick())
        self.assertIn(old_pid, ops.killed)
        self.assertEqual(Path(bh.last_id_path()).read_text(encoding="utf-8"), "500")
        new = ops.spawned[-1]
        self.assertEqual(new.args, ["claude", bh.PROMPT] + self.EXTRA)
        self.assertNotIn("--continue", new.args)
        self.assertEqual(ops.alive, [new], "同時只有一個 bridge-home")
        st = bh.load_state()
        self.assertEqual((st["current"], st["previous"], st["first_ctx"]), (NEW, OLD, 46000))
        self.assertEqual(st["swaps"][-1]["new_remote"], "cse_" + NEW[:4])
        self.assertFalse(os.path.exists(bh.marker_path()), "交接登記用過就清掉")
        self.assertEqual(ops.notes[-1][0], "status")
        self.assertIn("cse_" + NEW[:4], ops.notes[-1][1])
        self.assertTrue(os.path.exists(self.pdir / f"{OLD}.jsonl"), "舊對話不刪")
        ops.t += 600  # 換完不會馬上又換
        self.assertTrue(s.tick())
        self.assertEqual(len(ops.spawned), 2)

    def test_message_just_received_postpones_swap(self):
        """0.75.1 雲端實測重現：外掛記下讀到哪一則、還沒送進對話（約 1.5 秒）就換，那則會漏掉。換之前等一下，有變就這次不換。"""
        self.big()
        self.ready()
        Path(bh.last_id_path()).write_text("800", encoding="utf-8")
        ops = FakeOps(self)
        s = self.sup(ops)
        n = len(ops.spawned)

        def arrives(o):  # 等的這段時間收訊外掛又讀到一則
            if bh.read_last_id() == "800":
                Path(bh.last_id_path()).write_text("801", encoding="utf-8")
        ops.on_sleep = arrives
        self.assertTrue(s.tick())
        self.assertEqual(len(ops.spawned), n, "這次不換、舊的那場沒關")
        self.assertEqual(bh.read_last_id(), "801")
        self.assertNotIn("swapping", bh.load_state())
        ops.on_sleep = None
        s.tick()  # 下一次檢查沒有新動靜就照常換
        self.assertEqual(ops.spawned[-1].args, ["claude", bh.PROMPT] + self.EXTRA)

    def test_swap_failure_resumes_old(self):
        self.big()
        self.ready()
        Path(bh.last_id_path()).write_text("700", encoding="utf-8")
        ops = FakeOps(self, new_ok=False)
        s = self.sup(ops)
        s.tick()
        self.assertEqual(ops.spawned[-1].args, ["claude", "--resume", OLD] + self.EXTRA)
        self.assertEqual(len(ops.alive), 1)
        st = bh.load_state()
        self.assertEqual(st["current"], OLD)
        self.assertIn("沒有回應", st["last_fail"])
        self.assertEqual(Path(bh.last_id_path()).read_text(encoding="utf-8"), "700")
        self.assertEqual(ops.notes[-1][0], "msg")
        n = len(ops.spawned)
        ops.t += 3600
        s.tick()
        self.assertEqual(len(ops.spawned), n, "失敗後 24 小時內不再試")

    def test_new_session_exits_resumes_old(self):
        self.big()
        self.ready()
        ops = FakeOps(self, new_dies=True)
        s = self.sup(ops)
        s.tick()
        self.assertEqual(ops.spawned[-1].args[:3], ["claude", "--resume", OLD])
        self.assertIn("自己結束", bh.load_state()["last_fail"])

    def test_not_ready_no_swap(self):
        self.big()
        ops = FakeOps(self)
        s = self.sup(ops)
        self.assertTrue(s.tick())
        self.assertEqual(len(ops.spawned), 1)
        self.assertEqual(ops.killed, [])

    def test_child_exit_ends_supervisor(self):
        self.big()
        ops = FakeOps(self)
        s = self.sup(ops)
        ops.spawned[0].code = 0
        self.assertFalse(s.tick())
        self.assertEqual(len(ops.spawned), 1, "claude 自己結束不重開（跟原本 start.cmd 一樣）")


class Recover(Swap):
    """0.75.1：看守出錯不留下沒人看守的對話。原本 start.cmd 最後一行 `if errorlevel 1 claude.exe ...` 會在看守出錯結束時另開一場不會自動換的。"""

    def runner(self, ops, after=None):
        """跑 run()；after(ops) 在每次 sleep 後呼叫，用來讓 claude 結束。防無窮迴圈：假時間過 2 天就讓目前的 claude 正常結束。"""
        start = ops.t

        def hook(o):
            if after:
                after(o)
            if o.t - start > 2 * 86400:
                for p in o.alive:
                    p.code = 0
                o.alive = []
        ops.on_sleep = hook
        s = bh.Supervisor(self.EXTRA, str(self.cwd), ops, claude="claude")
        return s, s.run()

    def test_resume_fails_opens_new_session_still_supervised(self):
        self.big()
        bh.save_state({"current": OLD, "first_ctx": 40000})
        ops = FakeOps(self, resume_dies=True)
        s = bh.Supervisor(self.EXTRA, str(self.cwd), ops, claude="claude")
        s.start()
        self.assertEqual([p.args for p in ops.spawned], [["claude", "--resume", OLD] + self.EXTRA, ["claude"] + self.EXTRA])
        self.assertEqual(len(ops.alive), 1)
        ops.t += 60
        s.tick()
        self.assertEqual(bh.load_state()["current"], OLD, "新的那場還沒有紀錄：不要記成別場，等它有紀錄")
        self.write(NEW, [user(ops.t, "hi"), asst(ops.t + 1, 30000)], age=0)
        os.utime(self.pdir / f"{NEW}.jsonl", (ops.t + 1, ops.t + 1))
        s.tick()
        self.assertEqual(bh.load_state()["current"], NEW)

    def test_claude_error_exit_is_restarted_then_gives_up(self):
        self.big()
        bh.save_state({"current": OLD, "first_ctx": 40000})
        ops = FakeOps(self)

        def crash_after_a_while(o):
            for p in o.alive:
                if o.t - getattr(p, "born", o.t) > 600:
                    p.code = 1
            o.alive = [p for p in o.alive if p.code is None]
            for p in o.alive:
                p.born = getattr(p, "born", o.t)
        s, code = self.runner(ops, crash_after_a_while)
        self.assertEqual(code, 0, "放棄重開也回 0：start.cmd 不再另開沒人看守的 claude")
        self.assertEqual(len(ops.spawned), 1 + bh.MAX_RESTARTS)
        self.assertTrue(all(p.args[:3] == ["claude", "--resume", OLD] for p in ops.spawned))
        self.assertEqual(ops.notes[-1][0], "msg")
        self.assertIn("停止重開", ops.notes[-1][1])

    def test_clean_exit_ends_without_restart(self):
        self.big()
        bh.save_state({"current": OLD, "first_ctx": 40000})
        ops = FakeOps(self)

        def quit_later(o):
            if o.t - self.now > 3600:
                for p in o.alive:
                    p.code = 0
                o.alive = []
        s, code = self.runner(ops, quit_later)
        self.assertEqual((code, len(ops.spawned)), (0, 1))

    def test_check_error_keeps_watching(self):
        self.big()
        bh.save_state({"current": OLD, "first_ctx": 40000})
        ops = FakeOps(self)

        def quit_later(o):
            if o.t - self.now > 3600:
                for p in o.alive:
                    p.code = 0
                o.alive = []
        with mock.patch.object(bh, "blockers", side_effect=RuntimeError("壞掉")):
            s, code = self.runner(ops, quit_later)
        self.assertEqual((code, len(ops.spawned), ops.killed), (0, 1, []), "檢查出錯：claude 照跑，看守不結束")
        self.assertIn("看守檢查出錯", Path(bh.log_path()).read_text(encoding="utf-8"))
        self.assertTrue(any("連續 5 次" in t for _, t in ops.notes))

    def test_error_mid_swap_resumes_old(self):
        self.big()
        self.ready()
        Path(bh.last_id_path()).write_text("900", encoding="utf-8")
        bh.save_state({"current": OLD, "first_ctx": 40000})
        ops = FakeOps(self)
        real_spawn = ops.spawn

        def spawn(args, cwd, env):
            if bh.PROMPT in args:
                Path(bh.last_id_path()).write_text("905", encoding="utf-8")
                raise OSError("開不起來")
            return real_spawn(args, cwd, env)
        ops.spawn = spawn

        def quit_later(o):
            if o.t - self.now > 3 * 3600:
                for p in o.alive:
                    p.code = 0
                o.alive = []
        s, code = self.runner(ops, quit_later)
        self.assertEqual([p.args[:3] for p in ops.spawned], [["claude", "--resume", OLD]] * 2)
        st = bh.load_state()
        self.assertNotIn("swapping", st)
        self.assertEqual(st["current"], OLD)
        self.assertIn("換到一半", st["last_fail"])
        self.assertEqual(Path(bh.last_id_path()).read_text(encoding="utf-8"), "900", "收訊位置改回換之前")
        self.assertEqual(code, 0)

    def test_watcher_killed_mid_swap_recovers_on_next_start(self):
        self.big()
        Path(bh.state_dir()).mkdir(parents=True, exist_ok=True)
        Path(bh.last_id_path()).write_text("805", encoding="utf-8")
        bh.save_state({"current": OLD, "first_ctx": 40000, "swapping": {"at": self.now - 60, "old": OLD, "keep_id": "800"}})
        ops = FakeOps(self)
        stray = FakeProc(["claude", bh.PROMPT] + self.EXTRA)  # 被關掉的看守留下的新對話
        ops.alive.append(stray)
        s = bh.Supervisor(self.EXTRA, str(self.cwd), ops, claude="claude")
        s.start()
        self.assertIn(stray.pid, ops.killed, "沒人看守的 bridge-home 關掉，同時只留一個")
        self.assertEqual(ops.spawned[-1].args, ["claude", "--resume", OLD] + self.EXTRA)
        self.assertEqual(len(ops.alive), 1)
        st = bh.load_state()
        self.assertNotIn("swapping", st)
        self.assertTrue(st["last_fail_at"])
        self.assertEqual(Path(bh.last_id_path()).read_text(encoding="utf-8"), "800")
        self.assertEqual(ops.notes[-1][0], "msg")

    def test_main_exit_codes(self):
        with mock.patch.object(bh, "_single_instance", return_value=None), mock.patch("sys.stdout"):
            self.assertEqual(bh.main(["run", "--"] + self.EXTRA), 0, "已有看守在跑：不算出錯，start.cmd 不重跑")
        with mock.patch.object(bh.Supervisor, "run", side_effect=RuntimeError("壞掉")):
            self.assertEqual(bh.main(["run", "--"] + self.EXTRA), 1, "真的意外：start.cmd 隔 60 秒重跑看守")
        self.assertIn("看守意外結束", Path(bh.log_path()).read_text(encoding="utf-8"))


class Misc(unittest.TestCase):
    def test_project_dir_matches_claude_code_naming(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/h"}), mock.patch("os.path.abspath", side_effect=lambda p: p):
            self.assertEqual(os.path.basename(bh.project_dir(r"C:\Users\88691\Documents\Claude\bridge-home")),
                             "C--Users-88691-Documents-Claude-bridge-home")

    def test_single_instance(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": d}):
            a = bh._single_instance()
            self.assertIsNotNone(a)
            code = "import sys; sys.path.insert(0, sys.argv[1]); import bridge_home as b; print(b._single_instance() is None)"
            out = subprocess.run([sys.executable, "-c", code, str(REPO / "tools")], capture_output=True, text=True,
                                 env={**os.environ, "CLAUDE_CONFIG_DIR": d}).stdout.strip()
            self.assertEqual(out, "True")
            a.close()

    def test_question_detection(self):
        self.assertTrue(bh.asks_question("要不要推？"))
        self.assertTrue(bh.asks_question("Push now?\n"))
        self.assertFalse(bh.asks_question("交接已更新。"))


if __name__ == "__main__":
    unittest.main()
