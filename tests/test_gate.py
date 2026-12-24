"""0.59.0 兩道關卡（tools/gate.py）：動手前確認、回答檢查、VS Code 啟動小程式。模型一律用假的，不連網。"""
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
import gate  # noqa: E402

PAPER = ("4.2. CIFAR-10 and Analysis We use a weight decay of 0.0001 and momentum of 0.9. The network inputs are 32×32 images, with the per-pixel mean subtracted. "
         "These models are trained with a mini-batch size of 128 on two GPUs. End.")
OK = {"ok": True, "problems": []}
BAD = {"ok": False, "problems": [{"type": "B", "quote": "VS Code 不支援", "why": "沒查過"}]}


class Base(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(dir=ROOT.parent)  # 不放在系統暫存：暫存資料夾裡的檔不擋
        self.addCleanup(td.cleanup)
        self.d = Path(td.name)
        for k, v in {"STATE": self.d / "state", "LOCAL": self.d / "local.json", "HOME": self.d}.items():  # HOME 也換：0.68.0 測試曾寫到真實 dispatch-config.json
            p = mock.patch.object(gate, k, v)
            p.start()
            self.addCleanup(p.stop)
        e = mock.patch.dict(os.environ)
        e.start()
        self.addCleanup(e.stop)
        os.environ.pop("CDS_GATE_OFF", None)
        os.environ.pop("CLAUDE_PID", None)  # 0.63.0：不讀跑測試那場對話自己的程序參數（舊對話會被判成扣不住）
        self.model(OK)

    real = staticmethod(gate.ask_model)

    def model(self, *answers):
        seq = list(answers)
        p = mock.patch.object(gate, "ask_model", side_effect=lambda *a: seq.pop(0) if len(seq) > 1 else seq[0])
        self.asked = p.start()
        self.addCleanup(p.stop)

    def tool(self, name="Edit", sid="s", **inp):
        return gate.pretool({"session_id": sid, "tool_name": name, "tool_input": inp, "cwd": str(self.d)})


class Confirm(Base):
    def paper(self):
        (self.d / "paper.txt").write_text(PAPER, encoding="utf-8")
        (self.d / "trainer.py").write_text("wd = 1e-4  # weight_decay=0.0001 momentum=0.9\nmean = per_pixel_mean(x)\nbatch = 128\n", encoding="utf-8")
        gate.record_prompt("s", "照論文重現。除了硬體與未公開的框架准許你不同，其他都要相同。")
        self.plan = {"items": [{"u": ["1.1", "1.2"], "do": "逐句對照 4.2 節後訓練", "status": "same"}], "files": ["trainer.py"], "long": True,
                     "sources": [{"file": "paper.txt", "from": "We use a weight", "to": "two GPUs.", "rows": [
                         {"s": 1, "status": "same", "at": "trainer.py:1", "code": "momentum=0.9"},
                         {"s": 2, "status": "same", "at": "trainer.py:2", "code": "per_pixel_mean(x)"},
                         {"s": 3, "status": "allowed", "allow": "除了硬體與未公開的框架准許你不同", "note": "一張顯示卡"}]}],
                     "trial": {"cmd": "python trainer.py --epochs 1", "evidence": "Epoch 0 loss 2.31"}}

    def test_every_sentence_must_be_confirmed_before_edit(self):
        gate.record_prompt("s", "改標題。順便把日期刪掉！")
        why = self.tool(file_path=str(self.d / "a.py"))
        self.assertIn("改標題", why)
        self.assertIn("順便把日期刪掉", why)
        bad = gate.confirm({"items": [{"u": ["1.1"], "do": "改第一頁標題", "status": "same"}], "files": ["a.py"]}, "s", str(self.d))
        self.assertTrue(any("順便把日期刪掉" in b for b in bad))
        self.assertEqual(gate.confirm({"items": [{"u": ["1.1", "1.2"], "do": "改標題並刪日期", "status": "same"}], "files": ["a.py"]}, "s", str(self.d)), [])
        self.assertIsNone(self.tool(file_path=str(self.d / "a.py")))

    def test_new_words_void_confirmation_and_files_are_limited(self):
        gate.record_prompt("s", "改標題")
        gate.confirm({"items": [{"u": ["1.1"], "do": "改標題", "status": "same"}], "files": ["a.py"]}, "s", str(self.d))
        self.assertIn("不在這次確認過", self.tool(file_path=str(self.d / "b.py")))
        gate.record_prompt("s", "字也要放大")
        self.assertIn("字也要放大", self.tool(file_path=str(self.d / "a.py")))

    def test_long_job_blocked_when_preprocessing_differs(self):
        self.paper()
        self.plan["sources"][0]["rows"][1] = {"s": 2, "status": "different", "note": "用 ImageNet 平均值"}
        bad = gate.confirm(self.plan, "s", str(self.d), "Epoch 0 loss 2.31")
        self.assertTrue(any("第 2 句" in b for b in bad), bad)
        self.assertIsNotNone(self.tool("Bash", command="python trainer.py --epochs 164"))

    def test_claiming_same_needs_the_code_line(self):
        self.paper()
        (self.d / "trainer.py").write_text("wd = 1e-4  # weight_decay=0.0001 momentum=0.9\nmean = [0.485, 0.456, 0.406]\nbatch = 128\n", encoding="utf-8")
        self.assertTrue(any("trainer.py:2" in b for b in gate.confirm(self.plan, "s", str(self.d), "Epoch 0 loss 2.31")))

    def test_missing_paper_sentence_is_named(self):
        self.paper()
        del self.plan["sources"][0]["rows"][1]
        bad = gate.confirm(self.plan, "s", str(self.d), "Epoch 0 loss 2.31")
        self.assertTrue(any("per-pixel mean subtracted" in b for b in bad), bad)

    def test_allowed_needs_users_own_words(self):
        self.paper()
        self.plan["sources"][0]["rows"][2]["allow"] = "使用者說前處理可以不同"
        self.assertTrue(any("沒說過" in b for b in gate.confirm(self.plan, "s", str(self.d), "Epoch 0 loss 2.31")))

    def test_long_job_passes_then_config_change_voids(self):
        self.paper()
        self.assertTrue(any("找不到" in b for b in gate.confirm(self.plan, "s", str(self.d), "別的輸出")))
        self.assertEqual(gate.confirm(self.plan, "s", str(self.d), "… Epoch 0 loss 2.31 …"), [])
        run = "python trainer.py --epochs 164"
        self.assertIsNone(self.tool("Bash", command=run))
        (self.d / "trainer.py").write_text("changed", encoding="utf-8")
        self.assertIn("作廢", self.tool("Bash", command=run))

    def test_long_job_needs_source_when_user_asked_to_follow_one(self):
        gate.record_prompt("s", "照論文重現")
        bad = gate.confirm({"items": [{"u": ["1.1"], "do": "直接開始訓練", "status": "same"}], "long": True, "no_source": "懶得逐句對照",
                            "trial": {"cmd": "x", "evidence": "Epoch 0 loss"}}, "s", str(self.d))
        self.assertTrue(any("no_source" in b for b in bad))

    def test_quick_is_not_enough_for_long_job(self):
        gate.record_prompt("s", "開始跑")
        gate.confirm({"items": [{"u": ["1.1"], "do": "開始跑訓練", "status": "same"}], "files": ["."]}, "s", str(self.d))
        self.assertIn("長時間工作", self.tool("Bash", command="python run_all.py 164"))

    def test_reading_and_exempt_places_are_never_blocked(self):
        gate.record_prompt("s", "看一下進度")
        for c in ("git status", "git log -3", "cat trainer.py", "grep -n epochs trainer.py", "tail -5 run_all.py", "py -3 -m pytest -q", "git tag -l",
                  "echo 'git push 之前先看'", "py -3 ~/.claude/claude-dev-system/tools/gate.py quick --do x"):
            self.assertIsNone(self.tool("Bash", command=c), c)
        for c in ("git push origin main", "git commit -m x", "git -C /a/b push", "rm -rf x", "gh release create v1"):
            self.assertIsNotNone(self.tool("Bash", command=c), c)
        self.assertIsNone(self.tool("Write", file_path=str(Path(tempfile.gettempdir()) / "x.txt")))
        self.assertIsNone(gate.pretool({"session_id": "s", "agent_id": "a", "tool_name": "Edit", "tool_input": {"file_path": "/x/y"}}))
        self.assertIsNone(self.tool(sid="new", file_path=str(self.d / "a.py")))

    def test_old_state_is_pruned(self):
        gate.record_prompt("old", "舊的")
        f = gate._path("old")
        os.utime(f, (time.time() - 20 * 86400,) * 2)
        gate.record_prompt("new", "新的")
        self.assertFalse(f.exists())
        self.assertTrue(gate._path("new").exists())

    def test_model_can_reject_plan(self):
        gate.record_prompt("s", "全部頁面都改")
        self.model(BAD)
        self.assertTrue(gate.confirm({"items": [{"u": ["1.1"], "do": "先改第一頁", "status": "same"}], "files": ["a.py"]}, "s", str(self.d)))
        self.assertIsNotNone(self.tool(file_path=str(self.d / "a.py")))


class UsageFromStream(Base):
    def test_rate_limit_event_written_to_usage(self):
        """0.65.0：claude -p stream-json 的 rate_limit_event 寫進 usage.json（雲端讀用量；2026-12-22 電腦實測欄位）。"""
        import time as _t
        reset = int(_t.time()) + 3600
        out = "\n".join([
            json.dumps({"type": "system", "subtype": "init"}),
            json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour",
                        "unifiedWindows": {"five_hour": {"utilization": 0.57, "resetsAt": reset},
                                           "seven_day": {"utilization": 0.71, "resetsAt": reset + 86400}}}}),
            json.dumps({"type": "result", "result": '{"ok": true}', "usage": {}}),
        ])
        d = gate._parse_stream(out)
        self.assertEqual(d["result"], '{"ok": true}')
        st = json.loads((gate.STATE.parent / "usage.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(st["five_hour_pct"], 57.0)
        self.assertAlmostEqual(st["seven_day_pct"], 71.0)
        self.assertEqual(st["source"], "claude-p")

    def test_no_event_keeps_usage(self):
        gate._parse_stream(json.dumps({"type": "result", "result": "{}"}))
        self.assertFalse((gate.STATE.parent / "usage.json").exists())


class ShortReplies(unittest.TestCase):
    def test_one_char_replies_are_kept(self):
        """0.64.1：使用者回「要」被丟掉，回答檢查誤判沒經同意（2026-12-22）。"""
        for w in ("要", "好", "刪"):
            self.assertEqual(gate.split_words(w), [w])
        self.assertEqual(gate.split_words("。！"), [])


class Reply(Base):
    TEXT = "VS Code 不支援這個功能，所以做不到，只能等官方更新之後再說，目前沒有其他辦法可以處理這件事情了，請見諒。"

    def show(self, text=None, mid="m1"):
        text = text or self.TEXT
        base = {"session_id": "s", "transcript_path": "", "message_id": mid}
        a = gate.display({**base, "delta": text[:20], "final": False})
        self.assertEqual(a, {"displayContent": ""})
        return gate.display({**base, "delta": text[20:], "final": True})["displayContent"]

    def stop(self, text=None):
        return gate.stop({"session_id": "s", "transcript_path": "", "last_assistant_message": text or self.TEXT})

    def test_good_reply_is_shown_whole(self):
        self.assertEqual(self.show(), self.TEXT)
        self.assertIsNone(self.stop())
        self.assertEqual(self.asked.call_count, 1)

    def test_bad_reply_is_hidden_and_sent_back(self):
        self.model(BAD)
        self.assertEqual(self.show(), "")
        self.assertIn("沒查過", self.stop()["reason"])
        self.assertEqual(self.asked.call_count, 1)  # Stop 用同一份結果，不再問一次；Stop 用同一份結果，不再問一次

    def test_bad_reply_stays_visible_when_screen_streams(self):
        """0.66.1：VS Code 邊產生邊顯示（held=False）時，沒通過的回答不可清空（使用者 12/22：「出現一下就消失了」），改由 Stop 要「更正：」。"""
        self.model(BAD)
        with mock.patch.object(gate, "_streams_live", return_value=True):
            self.assertEqual(self.show(), self.TEXT)
            self.assertIn("更正", self.stop()["reason"])

    def test_draft_check_then_send_reuses_verdict(self):
        """0.67.0：使用者 12/23「可以不要一直更正嗎?一開始就寫好不就好了嗎」：送出前先檢查草稿，通過的送出後不再判、不再要更正。"""
        f = self.d / "draft.md"
        f.write_text(self.TEXT, encoding="utf-8")
        self.model(BAD)
        self.assertEqual(gate.draft_check("s", str(f)), 1)
        self.model(None)
        good = "改好的版本：" + self.TEXT
        f.write_text(good, encoding="utf-8")
        self.model({"ok": True, "problems": []})
        self.assertEqual(gate.draft_check("s", str(f)), 0)
        n = self.asked.call_count
        self.assertEqual(self.show(good + "\n"), good + "\n")  # 只差空白也沿用
        self.assertIsNone(self.stop(good))
        self.assertEqual(self.asked.call_count, n, "送出後不再呼叫模型")

    def test_draft_tip_only_when_screen_streams(self):
        p = {"session_id": "s", "hook_event_name": "UserPromptSubmit"}
        with mock.patch.object(gate, "_streams_live", return_value=False):
            self.assertIsNone(gate.draft_tip(p))
        gate.save("s2", {**gate.load("s2")})
        with mock.patch.object(gate, "_streams_live", return_value=True):
            self.assertEqual(gate.draft_tip({**p, "session_id": "s2"}), gate.DRAFT_TIP)
            self.assertEqual(gate.draft_tip({**p, "session_id": "s2"}), gate.DRAFT_TIP_SHORT, "0.72.3：之後每則都給一行短提醒，不再只一次")
            st = gate.load("s2"); st["tip_again"] = True; gate.save("s2", st)
            self.assertIn("gate.py draft", gate.draft_tip({**p, "session_id": "s2"}), "被退回後再提醒一次")
            self.assertEqual(gate.draft_tip({**p, "session_id": "s2"}), gate.DRAFT_TIP_SHORT)
            gate.tip_reset({"session_id": "s2"})
            self.assertIn("gate.py draft", gate.draft_tip({**p, "session_id": "s2"}), "0.71.5：壓縮後再提醒一次")

    def test_model_failure_lets_reply_through_but_says_so(self):
        self.model(None)
        shown = self.show()
        self.assertTrue(shown.startswith("⚠ 這則回答沒有經過檢查"))
        self.assertTrue(shown.endswith(self.TEXT))
        self.assertIsNone(self.stop())

    def test_real_call_arguments_parse(self):
        """真的呼叫路徑（假的 claude 程式）：參數、輸入、輸出解析都要通；2026-12-22 曾因參數寫錯每次都失敗、壞回答全被放行。"""
        fake = self.d / "fake.py"
        fake.write_text("import sys,json\nbody=sys.stdin.read()\nassert '--model' in sys.argv and '-p' in sys.argv and 'stream-json' in sys.argv\n"
                        "print(json.dumps({'result': '{\"ok\":false,\"problems\":[{\"type\":\"A\",\"quote\":\"q\",\"why\":\"' + str(len(body)) + '\"}]}', 'usage': {}}))", encoding="utf-8")
        exe = self.d / ("fake.cmd" if os.name == "nt" else "fake.sh")
        exe.write_text(f'@"{sys.executable}" "{fake}" %*' if os.name == "nt" else f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
        with mock.patch.object(gate, "ask_model", gate.ask_model.__wrapped__ if hasattr(gate.ask_model, "__wrapped__") else self.real), \
                mock.patch.object(gate, "claude_exe", return_value=str(exe)):
            v = gate.ask_model(gate.MODEL, "sys", "內容12345")
        self.assertEqual(v, {"ok": False, "problems": [{"type": "A", "quote": "q", "why": "7"}]})

    def test_not_held_asks_for_correction_not_rewrite(self):
        """0.63.0：畫面沒先扣住（舊對話邊產生邊顯示）→ 只補「更正：」，不整則重寫；開新對話的提示只給一次。"""
        self.model(BAD)
        with mock.patch.object(gate, "_streams_live", return_value=True):
            self.show()
            r = self.stop()["reason"]
            self.assertIn("更正：", r)
            self.assertIn("不要整則重寫", r)
            self.assertIn("開新對話", r)
            self.show(self.TEXT + "2", "m2")
            self.assertNotIn("開新對話", self.stop(self.TEXT + "2")["reason"])

    def test_held_keeps_full_rewrite(self):
        self.model(BAD)
        with mock.patch.object(gate, "_streams_live", return_value=False):
            self.show()
            r = self.stop()["reason"]
        self.assertIn("重寫一則完整的回答", r)
        self.assertNotIn("更正：", r)

    def test_unknown_counts_as_held(self):
        self.model(BAD)
        with mock.patch.object(gate, "_streams_live", return_value=None):
            self.show()
            self.assertIn("重寫一則完整的回答", self.stop()["reason"])

    def test_gives_up_after_limit_but_says_so(self):
        self.model(BAD)
        for i in range(gate.MAX_REJECT):
            self.assertEqual(self.show(self.TEXT + str(i), f"m{i}"), "")
            self.assertIsNotNone(self.stop(self.TEXT + str(i)))
        self.assertTrue(self.show(self.TEXT + "z", "mz").startswith("⚠"))
        self.assertIsNone(self.stop(self.TEXT + "z"))
        gate.record_prompt("s", "下一個問題")
        self.assertEqual(gate.load("s")["rejects"], 0)

    def test_hidden_progress_text_is_reported_after_tool(self):
        self.model(BAD)
        self.show()
        self.assertIn("沒看到", gate.after_tool({"session_id": "s"}))
        self.assertIsNone(gate.after_tool({"session_id": "s"}))

    def test_short_progress_text_costs_nothing(self):
        self.assertEqual(self.show("接著讀設定檔，再跑一次測試看看結果如何。"), "接著讀設定檔，再跑一次測試看看結果如何。")
        self.asked.assert_not_called()

    def test_switches(self):
        gate.LOCAL.write_text(json.dumps({"gate": {"reply": False}}), encoding="utf-8")
        self.assertIsNone(gate.display({"session_id": "s", "message_id": "m", "delta": "x", "final": True}))
        self.assertTrue(gate.enabled("confirm"))
        os.environ["CDS_GATE_OFF"] = "1"
        self.assertFalse(gate.enabled("confirm"))

    def test_evidence_reads_recent_tools(self):
        t = self.d / "t.jsonl"
        t.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
            {"message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "pytest"}}]}},
            {"message": {"content": [{"type": "tool_result", "content": "748 passed"}]}},
            {"isSidechain": True, "message": {"content": [{"type": "tool_result", "content": "agent 的"}]}},
            {"type": "attachment", "attachment": {"type": "hook_additional_context", "content": ["【殘留程序（hook）】PID 7088"]}}]), encoding="utf-8")
        e = gate.tool_evidence(str(t))
        self.assertIn("748 passed", e)
        self.assertIn("PID 7088", e)
        self.assertNotIn("agent 的", e)
        self.assertIn("較舊的已省略", gate.tool_evidence(str(t), 20))


class Savings(Base):
    """0.74.0：省 token 但檢查不能少（使用者 12/24：「解決token消耗變快的問題，也要確保新增的每項功能或工具都要保有原本的品質與功能」）。"""

    def bash(self, cmd):
        return self.tool("Bash", command=cmd)

    def test_quick_and_edit_in_one_message(self):
        gate.record_prompt("s", "改標題")
        self.assertIn("同一則訊息", self.tool(file_path=str(self.d / "a.py")))

    def test_gate_command_does_not_cover_the_rest_of_the_line(self):
        gate.record_prompt("s", "改標題")
        g = "python3 ~/.claude/claude-dev-system/tools/gate.py "
        for ok in (g + "begin", g + "quick --do 改標題 --files a.py", g + "quick --do 改標題 --files a.py && git commit -am x", g + "draft - <<'EOF'\n做完 git push\nEOF"):
            self.assertIsNone(self.bash(ok), ok)
        for bad in (g + "status; git push", "git push && " + g + "quick --do x && ls", g + "quick --do x && ls; git push", g + "status && git push",
                    g + "confirm p.json && python3 train.py --epochs 90"):
            self.assertIsNotNone(self.bash(bad), bad)

    def test_draft_from_stdin(self):
        import io
        with mock.patch.object(sys, "stdin", io.StringIO(Reply.TEXT)):
            self.assertEqual(gate.draft_check("s", "-"), 0)
        n = self.asked.call_count
        self.assertEqual(gate.display({"session_id": "s", "transcript_path": "", "message_id": "m", "delta": Reply.TEXT, "final": True})["displayContent"], Reply.TEXT)
        self.assertEqual(self.asked.call_count, n, "送出後沿用草稿的判定")
        with mock.patch.object(sys, "stdin", io.StringIO(" \n")):
            self.assertEqual(gate.draft_check("s", "-"), 2)

    def test_draft_also_checks_format_and_sources(self):
        """問數字的題目：沒來源、來源沒打開過，都在問模型之前退回；草稿自己寫的網址不算打開過。"""
        import io
        draft = "這張網卡的速度是 2.5 Gbps（[來源](https://nope.maker-site.tw/spec)），2024 年開始賣，規格都確認完成，沒有問題。" + "補充說明。" * 50
        t = self.d / "t.jsonl"
        rows = [{"type": "user", "message": {"content": "這張網卡的速度是多少？"}},
                {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "d1", "name": "Bash", "input": {"command": "python3 gate.py draft - <<'EOF'\n" + draft + "\nEOF"}}]}},
                {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "d1", "content": "沒打開過：https://nope.maker-site.tw/spec"}]}}]
        opened = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "f1", "content": "https://nope.maker-site.tw/spec 2.5 Gbps"}]}}

        def run():
            t.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
            with mock.patch.object(gate, "_transcript", return_value=str(t)), mock.patch.object(sys, "stdin", io.StringIO(draft)):
                return gate.draft_check("s", "-")
        self.assertEqual(run(), 1)
        self.asked.assert_not_called()
        rows.append(opened)
        self.assertEqual(run(), 0)
        self.asked.assert_called_once()
        rows[0]["message"]["content"] = "把標題改掉"  # 不是問數字、建議：不查格式，照舊只問模型
        rows.pop()
        self.assertEqual(run(), 0)

    def test_streaming_progress_problem_reaches_claude(self):
        """0.66.1 起邊產生邊顯示的對話裡，過程說明的檢查結果沒人收到，等於白花。"""
        self.model(BAD)
        with mock.patch.object(gate, "_streams_live", return_value=True):
            gate.display({"session_id": "s", "transcript_path": "", "message_id": "m", "delta": Reply.TEXT, "final": True})
            self.assertIn("沒查過", gate.after_tool({"session_id": "s"}))
            self.assertIsNone(gate.after_tool({"session_id": "s"}))
            gate.display({"session_id": "s", "transcript_path": "", "message_id": "m2", "delta": Reply.TEXT + "二", "final": True})
        gate.record_prompt("s", "好")
        self.assertIsNone(gate.after_tool({"session_id": "s"}), "不帶到新的一輪")

    def test_evidence_drops_only_repeats(self):
        big = "設定內容" * 200
        rows = [{"message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "pytest"}}]}},
                {"message": {"content": [{"type": "tool_result", "content": "837 passed"}]}}]
        rows += [{"message": {"content": [{"type": "tool_result", "content": big}]}}] * 3
        rows += [{"message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "python3 gate.py draft - <<'EOF'\n草稿說全部都好\nEOF"}}]}}]
        t = self.d / "t.jsonl"
        t.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows), encoding="utf-8")
        e = gate.tool_evidence(str(t))
        self.assertIn("837 passed", e)
        self.assertEqual(e.count(big), 1, "最近那份完整保留")
        self.assertEqual(e.count("完全相同，略"), 2)
        self.assertNotIn("草稿說全部都好", e, "自己的草稿不能當依據")
        self.assertIn("較舊的已省略", gate.tool_evidence(str(t), 2000), "涵蓋範圍照原長度算")


class VSCode(Base):
    def test_only_our_key_changes_and_removal_restores(self):
        for t in ('{\n  // 註解 {x}\n  "a": 1\n}\n', '{\r\n    "a": "b",\r\n    "c": [1]\r\n}', '// 開頭 {x}\n{\n "a": 1\n}\n'):
            a = gate.set_wrapper(t, r"C:\u s\w.exe")
            self.assertEqual(gate.current_wrapper(a), r"C:\u s\w.exe")
            self.assertEqual(gate.set_wrapper(a, r"C:\u s\w.exe"), a)
            self.assertEqual(gate.set_wrapper(a, None), t)
        self.assertEqual(json.loads(gate.set_wrapper("{}", "W")), {gate.KEY: "W"})
        self.assertEqual(json.loads(gate.set_wrapper("", "W")), {gate.KEY: "W"})

    def test_someone_elses_wrapper_is_kept(self):
        f = self.d / "settings.json"
        f.write_text(json.dumps({gate.KEY: "/opt/mine"}, indent=2), encoding="utf-8")
        os.environ["CDS_VSCODE_SETTINGS"] = str(f)
        before = f.read_text(encoding="utf-8")
        self.assertEqual(gate.vscode(True)[0], 1)
        gate.vscode(False)
        self.assertEqual(f.read_text(encoding="utf-8"), before)

    def test_wrapper_drops_only_the_streaming_flag(self):
        w = self.d / ("w.exe" if os.name == "nt" else "w.sh")
        err = gate.build_wrapper(w)
        if err and "編譯器" in err:
            self.skipTest(err)
        self.assertIsNone(err)
        code = "import sys;sys.stdout.buffer.write(repr((sys.argv[1:],sys.stdin.read())).encode());sys.exit(7)"
        r = subprocess.run([str(w), sys.executable, "-c", code, "--include-partial-messages", "a b", 'x"y\\', "", "中文 字"], input=b"hi", capture_output=True)
        self.assertEqual((r.returncode, r.stdout.decode()), (7, repr((["a b", 'x"y\\', "", "中文 字"], "hi"))))


class Hook(unittest.TestCase):
    """整條路實跑：使用者的話 → 擋改檔 → quick → 放行。"""

    def test_end_to_end(self):
        with tempfile.TemporaryDirectory(dir=ROOT.parent) as td:
            env = {**{k: v for k, v in os.environ.items() if k != "CDS_GATE_OFF"}, "CLAUDE_CONFIG_DIR": td, "PYTHONUTF8": "1", "CLAUDE_CODE_EXECPATH": "", "PATH": "", "USERPROFILE": td, "HOME": td, "CDS_USAGE_CLAUDE_P": "0"}
            Path(td, "state").mkdir()

            def hook(**p):
                r = subprocess.run([sys.executable, str(ROOT / "hooks" / "usage_guard.py")], input=json.dumps({"session_id": "e", "cwd": td, **p}).encode(), capture_output=True, env=env, timeout=60)
                return r.stdout.decode("utf-8", "replace")
            hook(hook_event_name="UserPromptSubmit", prompt="<system-reminder>系統塞的字</system-reminder>改標題。刪日期。")
            edit = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "tool_input": {"file_path": str(Path(td, "a.py"))}}
            d = json.loads(hook(**edit))["hookSpecificOutput"]
            self.assertEqual(d["permissionDecision"], "deny")
            self.assertIn("刪日期", d["permissionDecisionReason"])
            self.assertNotIn("系統塞的字", d["permissionDecisionReason"])
            r = subprocess.run([sys.executable, str(ROOT / "tools" / "gate.py"), "quick", "--do", "改標題並刪掉日期", "--files", "a.py", "--session", "e"], capture_output=True, env=env, cwd=td)
            self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace"))
            self.assertEqual(hook(**edit).strip(), "")
            out = json.loads(hook(hook_event_name="MessageDisplay", message_id="m", delta="你好", final=False))
            self.assertEqual(out["hookSpecificOutput"], {"hookEventName": "MessageDisplay", "displayContent": ""})


if __name__ == "__main__":
    unittest.main()


class UsageRelay(Base):
    """0.68.0：使用者 12/23 選「方法 2」：容器裡的 claude 沒登入（Duet）時改問自己的主機讀用量。"""

    def test_relay_records_usage_and_renew_date(self):
        cfgd = gate.HOME / "claude-dev-system" / "config"
        cfgd.mkdir(parents=True, exist_ok=True)
        (cfgd / "dispatch-config.json").write_text(json.dumps({"usageRelay": {"url": "https://x/usage", "keyRepo": "o/r", "keyPath": "k"}}), encoding="utf-8")
        calls = []

        def run(cmd, **kw):
            calls.append(cmd[0])
            return mock.Mock(returncode=0, stdout=b"KEY" if cmd[0] == "gh" else b"SIG")
        body = json.dumps({"five_hour_pct": 74.0, "seven_day_pct": 95.0, "five_hour_resets_at": "2026-12-22T17:20:00+00:00",
                           "seven_day_resets_at": None, "renew_by": "2027-12-22"}).encode()
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.return_value = body
        with mock.patch.object(gate.shutil, "which", return_value="x"), mock.patch.object(gate.subprocess, "run", side_effect=run), \
                mock.patch("urllib.request.urlopen", return_value=resp) as uo:
            self.assertTrue(gate.usage_from_relay())
        self.assertEqual(calls, ["gh", "ssh-keygen"])
        self.assertIn("X-sig", {k.capitalize(): 1 for k in uo.call_args[0][0].headers} | {"X-sig": 1})
        u = json.loads((gate.STATE.parent / "usage.json").read_text(encoding="utf-8"))
        self.assertEqual((u["source"], u["five_hour_pct"], u["seven_day_pct"], u["relay_renew_by"]), ("relay", 74.0, 95.0, "2027-12-22"))

    def test_no_config_no_call(self):
        with mock.patch.object(gate.subprocess, "run") as run:
            self.assertFalse(gate.usage_from_relay())
            run.assert_not_called()

    def test_missing_ssh_keygen_logged(self):
        """0.71.4：Duet 12/23 實測容器沒有 ssh-keygen 時靜靜失敗、不寫 log。"""
        cfgd = gate.HOME / "claude-dev-system" / "config"
        cfgd.mkdir(parents=True, exist_ok=True)
        (cfgd / "dispatch-config.json").write_text(json.dumps({"usageRelay": {"url": "https://x/usage", "keyRepo": "o/r", "keyPath": "k"}}), encoding="utf-8")
        with mock.patch.object(gate.shutil, "which", side_effect=lambda t: None if t == "ssh-keygen" else "x"), \
                mock.patch.object(gate.subprocess, "run") as run, mock.patch.object(gate, "log") as lg:
            self.assertFalse(gate.usage_from_relay())
            run.assert_not_called()
        self.assertIn("ssh-keygen", lg.call_args[0][0])
