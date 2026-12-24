"""設定視窗真的開起來操作：按按鈕、改欄位、套用、匯入匯出、備份還原、關窗。
視窗、事件、背景執行緒、檔案都是真的；換掉的只有：對話框（自動回答並記下內容）、環境偵測、GitHub 檢查、金鑰測試的網路。
沒有 tkinter 或沒有螢幕（多數雲端機）就略過；Linux 可用 `xvfb-run -a python3 -m unittest tests.test_gui_window`。
Windows／macOS 會在桌面上連續開關二十幾次全螢幕視窗，所以預設略過；要跑先設環境變數 CDS_WINDOW_TEST=1。"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "installer"))
sys.path.insert(0, str(REPO / "tests"))

try:
    if sys.platform in ("win32", "darwin") and not os.environ.get("CDS_WINDOW_TEST"):
        raise RuntimeError("桌面會一直跳視窗，設 CDS_WINDOW_TEST=1 才跑")
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    import gui
    WHY = ""
except Exception as e:  # noqa: BLE001  沒有 tkinter（ImportError）或沒有螢幕（TclError）
    WHY = f"沒跑視窗測試：{type(e).__name__}: {e}"

from cds import gui_model as gm, web  # noqa: E402
from cds.paths import Layout  # noqa: E402
from test_gui_model import FULL, fake_env  # noqa: E402
from test_installer import fake_importer  # noqa: E402


class Dialogs:
    """messagebox／filedialog 的替身：照 answers 依序回答，全部記下來。沒準備答案的「問題」直接算失敗，不會卡住。"""

    def __init__(self):
        self.seen, self.answers = [], []

    def _ask(self, kind):
        def f(title="", message="", **kw):
            self.seen.append((kind, title or kw.get("title", ""), message))
            if kind in ("showinfo", "showerror"):
                return "ok"
            if not self.answers:
                raise AssertionError(f"沒預期會問：{title}／{message}")
            return self.answers.pop(0)
        return f

    def __getattr__(self, name):
        return self._ask(name)

    def last(self):
        return self.seen[-1]


@unittest.skipIf(WHY, WHY)
class Window(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cds-win-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.lay = Layout(self.tmp / ".claude")
        self.lay.home.mkdir()
        self.dlg = Dialogs()
        real = gm.read_state

        def read_state(lay, **kw):
            return real(lay, repo=REPO, env=fake_env, importer=fake_importer(FULL), ffmpeg=lambda: "ff")
        self.opened = []
        for p in (mock.patch.object(gui, "messagebox", self.dlg), mock.patch.object(gui, "filedialog", self.dlg),
                  mock.patch.object(gui.gm, "read_state", read_state), mock.patch.object(gui.App, "_auto_check_update", lambda *a: None),
                  mock.patch.object(gui.webbrowser, "open", self.opened.append),
                  mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.lay.home), "HOME": str(self.tmp), "USERPROFILE": str(self.tmp)})):
            p.start()
            self.addCleanup(p.stop)
        self.errors = []
        self.open()

    def open(self):
        self.root = tk.Tk()
        self.root.report_callback_exception = lambda t, v, tb: self.errors.append(v)  # Tk 預設只印到 stderr，測試會看不到
        self.app = gui.App(self.root, self.lay)
        self.addCleanup(self.close)
        self.idle()

    def close(self):
        if self.alive():
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):  # 還排著的定時工作先取消，關窗後才不會印一堆 Tcl 訊息
                self.root.tk.call("after", "cancel", job)
            self.root.destroy()
        self.assertEqual(self.errors, [], "視窗事件裡丟了例外")

    def alive(self):
        try:
            return bool(self.root.winfo_exists())
        except tk.TclError:
            return False

    def pump(self, sec=0.0):
        end = time.time() + sec
        while True:
            if not self.alive():
                return
            self.root.update()
            if time.time() >= end:
                return
            time.sleep(0.01)

    def idle(self, timeout=60):
        """等背景工作做完、畫面更新完。"""
        end = time.time() + timeout
        while self.alive() and (self.app.busy or not self.app.q.empty() or not self.app.state):
            self.assertLess(time.time(), end, "背景工作沒有結束：\n" + (self.logtext() if self.alive() else ""))
            self.pump(0.02)
        self.pump(0.15)

    def logtext(self):
        return self.app.log.get("1.0", "end")

    def widgets(self, cls, root=None):
        out, todo = [], [root or self.root]
        while todo:
            w = todo.pop()
            todo += w.winfo_children()
            if isinstance(w, cls):
                out.append(w)
        return out

    def button(self, text, root=None):
        hits = [b for b in self.widgets(gui.ttk.Button, root) if b.cget("text") == text]
        self.assertTrue(hits, f"找不到按鈕「{text}」")
        return hits[0]

    def apply(self):
        self.dlg.answers = [True]
        self.app.apply_btn.invoke()
        self.idle()

    def install(self):
        self.apply()
        self.assertIn("=== 套用完成", self.logtext())

    # ---------- 開窗、套用 ----------
    def test_first_open_then_install(self):
        self.assertIn("尚未安裝", self.app.title_var.get())
        self.assertIn("安裝核心", self.app.diff_text.get("1.0", "end"))
        self.dlg.answers = [False]
        self.app.apply_btn.invoke()
        self.pump(0.3)
        self.assertFalse(self.lay.settings.exists(), "確認視窗按「否」就什麼都不寫")
        self.install()
        self.assertTrue(self.lay.settings.exists())
        self.assertIn("已安裝：v", self.app.title_var.get())
        self.assertEqual(self.app.diff_var.get(), "將變更：無（按套用不會動任何東西）", "套用後重讀，表單應無差異")
        self.app.apply_btn.invoke()
        self.assertEqual(self.dlg.last()[2], "沒有變更。")

    def test_change_values_apply_and_reopen(self):
        self.install()
        self.app.five_var.set("88")
        self.app.dl_var.set(str(self.tmp / "影片"))
        self.app.sguard_var.set(not self.app.sguard_var.get())
        want = self.app.sguard_var.get()
        self.app.update_diff()
        self.assertIn("共 3 項", self.app.diff_var.get())
        self.apply()
        self.close()
        self.open()
        self.assertEqual(float(self.app.five_var.get()), 88)
        self.assertEqual(self.app.dl_var.get(), str(self.tmp / "影片"))
        self.assertEqual(self.app.sguard_var.get(), want)

    def test_bad_number_is_explained_and_blocks_buttons(self):
        for bad in ("abc", "0", "-5", "nan", ""):
            self.app.five_var.set(bad)
            self.app.update_diff()
            self.assertIn("表單有誤", self.app.diff_var.get(), bad)
        self.app.apply_btn.invoke()
        self.assertEqual(self.dlg.last()[0], "showerror")
        self.assertFalse(self.app.busy)
        self.button("取消（恢復成目前狀態）").invoke()
        self.idle()
        self.assertNotIn("表單有誤", self.app.diff_var.get(), "按取消回到目前狀態")

    def test_presets_only_change_the_form(self):
        self.install()
        self.button("全部關閉").invoke()
        self.assertFalse(self.app.web_var.get() or self.app.video_var.get() or self.app.guard_var.get())
        self.button("全部啟用").invoke()
        self.assertTrue(self.app.web_var.get() and self.app.video_var.get() and self.app.guard_var.get())
        self.assertTrue(all(v.get() for v in self.app.server_vars.values()), "每個聯網來源都勾起來")
        self.assertFalse(web.local_path(self.lay).exists() and web.load_local(self.lay).get("disabled"), "還沒按套用，設定檔不動")

    # ---------- 金鑰 ----------
    def test_keys_add_remove_status_mode_and_save(self):
        self.install()
        a = self.app
        self.assertEqual(a.key_status["exa"].get(), "未設定")
        self.assertIn("disabled", a.mode_boxes["exa"].state(), "沒金鑰不能選模式")
        a.key_vars["exa"][0].set("EXA-ONE")
        self.assertEqual(a.key_status["exa"].get(), "將更新")
        self.assertNotIn("disabled", a.mode_boxes["exa"].state())
        self.button("＋ 再加一把", a.key_frames["exa"]).invoke()
        a.key_vars["exa"][1].set("EXA-TWO")
        a.note_vars["exa"][1].set("b@example.com")
        self.assertEqual(a.key_status["exa"].get(), "將更新（2 把）")
        ent = [e for e in self.widgets(gui.ttk.Entry, a.key_frames["exa"]) if e.cget("show")][0]
        self.assertEqual(ent.cget("show"), "•", "預設遮住")
        self.apply()
        self.assertEqual(web.load_local(self.lay)["keys"]["exa"], ["EXA-ONE", "EXA-TWO"])
        self.assertNotIn("EXA-ONE", self.logtext(), "紀錄不可印出金鑰")
        self.assertEqual(self.app.key_status["exa"].get(), "已設定 2 把")
        dels = [b for b in self.widgets(gui.ttk.Button, a.key_frames["exa"]) if b.cget("text") == "刪除"]
        min(dels, key=lambda b: int(b.grid_info()["row"])).invoke()  # 按第 1 把的「刪除」
        self.assertEqual((a._key_pairs("exa")), (["EXA-TWO"], ["b@example.com"]), "備註跟著它那把金鑰")
        a._key_remove("exa", 0)
        self.assertEqual(a.key_status["exa"].get(), "將清除")
        self.assertIn("disabled", a.mode_boxes["exa"].state())
        self.assertEqual(len(a.key_vars["exa"]), 1, "清空後仍留一格可填")

    def test_key_test_button_reports_result(self):
        a = self.app
        btn = [b for b in self.widgets(gui.ttk.Button, a.key_frames["exa"]) if b.cget("text") == "測試"][0]
        btn.invoke()
        self.assertEqual(self.dlg.last()[2], "請先輸入金鑰")
        a.key_vars["exa"][0].set("SECRET-KEY")
        got = []

        def test_key(n, v, keys):
            got.append((n, v))
            return False, "金鑰無效（401）"
        with mock.patch.object(gui.gm, "test_key", test_key):
            btn = [b for b in self.widgets(gui.ttk.Button, a.key_frames["exa"]) if b.cget("text") == "測試"][0]
            btn.invoke()
            self.idle()
        self.assertEqual(got, [("exa", "SECRET-KEY")])
        self.assertEqual(a.key_status["exa"].get(), "#1 ❌ 無效 金鑰無效（401）")
        self.assertNotIn("SECRET-KEY", self.logtext())

    # ---------- 匯出、匯入、備份 ----------
    def test_export_without_keys_then_import(self):
        self.install()
        self.app.key_vars["exa"][0].set("EXA-ONE")
        self.app.five_var.set("77")
        self.apply()
        out = self.tmp / "p.json"
        self.dlg.answers = [False, str(out)]
        self.button("匯出設定").invoke()
        self.assertNotIn("EXA-ONE", out.read_text(encoding="utf-8"), "選「否」不可含金鑰")
        self.app.five_var.set("55")
        self.dlg.answers = [str(out)]
        self.button("匯入設定").invoke()
        self.assertEqual(float(self.app.five_var.get()), 77)
        self.assertEqual(self.app.diff_var.get(), "將變更：無（按套用不會動任何東西）", "匯出再匯入應等於目前設定")

    def test_export_with_keys_moves_to_new_machine(self):
        self.install()
        self.app.key_vars["gemini"][0].set("G-ONE")
        self.app.note_vars["gemini"][0].set("a@example.com")
        self.apply()
        out = self.tmp / "k.json"
        self.dlg.answers = [True, str(out)]
        self.button("匯出設定").invoke()
        self.close()
        self.lay = Layout(self.tmp / "new" / ".claude")
        self.lay.home.mkdir(parents=True)
        self.open()
        self.dlg.answers = [str(out)]
        self.button("匯入設定").invoke()
        self.assertEqual(self.app._key_pairs("gemini"), (["G-ONE"], ["a@example.com"]))
        self.apply()
        self.assertEqual(web.load_local(self.lay)["keys"]["gemini"], "G-ONE")

    def test_import_rejects_wrong_file(self):
        for body in ("{壞", "[]", '{"x": 1}'):
            f = self.tmp / "bad.json"
            f.write_text(body, encoding="utf-8")
            before = self.app._collect()
            self.dlg.answers = [str(f)]
            self.button("匯入設定").invoke()
            self.assertEqual(self.dlg.last()[:2], ("showerror", "匯入失敗"), body)
            self.assertEqual(self.app._collect(), before, "匯入失敗，表單不動")
        self.dlg.answers = [""]
        self.button("匯入設定").invoke()  # 在選檔視窗按取消

    def test_backup_restore(self):
        self.button("備份／還原").invoke()
        self.assertEqual(self.dlg.last()[2], "沒有 settings.json 備份")
        self.lay.settings.write_text('{"theme": "mine"}', encoding="utf-8")
        self.install()
        self.assertIn("hooks", json.loads(self.lay.settings.read_text(encoding="utf-8")))
        self.button("備份／還原").invoke()
        win = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
        lb = self.widgets(tk.Listbox, win)[0]
        self.button("還原選取的備份", win).invoke()
        self.assertTrue(win.winfo_exists(), "沒選備份就按還原：不動作")
        lb.selection_set("end")
        self.dlg.answers = [True]
        self.button("還原選取的備份", win).invoke()
        self.idle()
        self.assertEqual(json.loads(self.lay.settings.read_text(encoding="utf-8")), {"theme": "mine"})

    # ---------- 檢查、解除安裝、功能總覽 ----------
    def test_verify_and_uninstall(self):
        self.install()
        with mock.patch.object(gui.commands, "verify", lambda *a, **k: (0, ["✅ 全部通過"])):
            self.button("檢查（verify）").invoke()
            self.idle()
        self.assertIn("✅ 全部通過", self.logtext())
        self.dlg.answers = [False]
        self.button("解除安裝").invoke()
        self.assertTrue(self.lay.manifest.exists(), "按否不動")
        self.dlg.answers = [True]
        self.button("解除安裝").invoke()
        self.idle()
        self.assertFalse(self.lay.manifest.exists())
        self.assertIn("尚未安裝", self.app.title_var.get())

    def test_whats_new_window(self):
        self.button("功能總覽").invoke()
        self.pump(0.2)
        w = self.app._wn_win
        texts = [x.cget("text") for x in self.widgets(tk.Label, w)]
        _title, rows = gm.read_whats_new(REPO)
        self.assertGreaterEqual(len(texts), 3 * len(rows), "每一列都畫出來")
        self.button("功能總覽").invoke()
        self.assertIs(self.app._wn_win, w, "再按一次回到同一個視窗，不另開")

    # ---------- 忙碌、錯誤、關窗 ----------
    def test_one_job_at_a_time_and_job_errors_are_logged(self):
        import threading
        go = threading.Event()
        self.app._run_bg(lambda: go.wait(20), refresh_after=False, what="測試工作")
        self.assertIn("disabled", self.app.apply_btn.state())
        self.button("檢查（verify）").invoke()
        self.assertIn("測試工作", self.dlg.last()[2])
        self.app.on_close()
        self.assertTrue(self.alive(), "工作跑到一半不能關窗")
        go.set()
        self.idle()
        self.assertNotIn("disabled", self.app.apply_btn.state())

        def boom():
            raise RuntimeError("壞了")
        self.app._run_bg(boom, refresh_after=False)
        self.idle()
        self.assertIn("❌ 例外：RuntimeError: 壞了", self.logtext())
        self.assertFalse(self.app.busy, "出錯後按鈕要能再按")

    def test_close_with_unsaved_changes(self):
        self.install()
        self.app.five_var.set("66")
        self.dlg.answers = [None]
        self.app.on_close()
        self.assertTrue(self.alive(), "取消＝回到視窗")
        self.dlg.answers = [True]
        self.app.on_close()
        self.idle()
        self.assertFalse(self.alive(), "是＝套用後關閉")
        self.open()
        self.assertEqual(float(self.app.five_var.get()), 66, "關窗前真的套用了")
        self.app.five_var.set("50")
        self.dlg.answers = [False]
        self.app.on_close()
        self.assertFalse(self.alive(), "否＝放棄變更關閉")
        self.open()
        self.assertEqual(float(self.app.five_var.get()), 66)
        self.app.on_close()
        self.assertFalse(self.alive(), "沒有變更：不問，直接關")

    def test_failed_apply_keeps_window_open(self):
        self.install()
        self.app.five_var.set("66")
        self.dlg.answers = [True]
        with mock.patch.object(gui.gm, "apply_form", lambda *a, **k: 1):
            self.app.on_close()
            self.idle()
        self.assertTrue(self.alive(), "套用有失敗，視窗要留著讓人看紀錄")
        self.assertIn("有項目失敗", self.logtext())

    def test_state_read_failure_is_shown(self):
        def boom(*_a, **_k):
            raise ValueError("manifest 壞了")
        with mock.patch.object(gui.gm, "read_state", boom):
            self.app.refresh()
            self.idle()
        self.assertEqual(self.dlg.last()[:2], ("showerror", "讀取狀態失敗"))
        self.assertFalse(self.app.busy)

    # ---------- 版面 ----------
    def test_sections_do_not_overlap_and_everything_is_reachable(self):
        self.root.geometry("980x720+0+0")
        self.pump(0.5)
        c, st = self.app.canvas, self.app.stack
        self.assertGreater(len(st.cards), 5)
        last = -1
        for card in st.cards:
            _x0, y0, _x1, y1 = c.coords(card["box"])
            self.assertGreater(c.coords(card["title"])[1], last, "標題不可疊到上一區")
            self.assertGreater(y1, y0)
            last = y1
        self.assertGreaterEqual(float(str(c.cget("scrollregion")).split()[3]), last, "捲得到最後一區")

    def test_wheel_scrolls_page_but_never_changes_values(self):
        before = self.app.five_var.get()
        spin = self.widgets(gui.ttk.Spinbox)[0]
        top = self.app.canvas.canvasy(0)
        spin.event_generate("<MouseWheel>", delta=-120)
        if self.app.smooth.job is None and self.app.canvas.canvasy(0) == top:
            self.app._wheel(-120)  # Linux 的 Tk 8.6 不送 MouseWheel，直接走同一個處理函式
        self.pump(0.6)
        self.assertEqual(self.app.canvas.canvasy(0) - top, 60, "一格滾輪捲 60 像素")
        self.assertEqual(self.app.five_var.get(), before, "滾輪不可改到數字")

    def test_disabled_server_is_saved(self):
        self.install()
        self.app.web_var.set(True)
        self.app.server_vars["jina"].set(False)
        self.app.update_diff()
        self.apply()
        self.assertFalse(self.app.server_vars["jina"].get())
        self.assertNotIn("jina", json.loads(web.registry_path(self.lay).read_text(encoding="utf-8"))["servers"])


@unittest.skipIf(WHY, WHY)
class SelfCheck(unittest.TestCase):
    def test_selfcheck_writes_state_without_window(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "s.json"
            with mock.patch.object(gui.tk, "Tk", side_effect=AssertionError("不該開視窗")):
                self.assertEqual(gui.main(["--claude-home", str(Path(d) / "h"), "--selfcheck", str(out)]), 0)
            self.assertFalse(json.loads(out.read_text(encoding="utf-8"))["installed"])


if __name__ == "__main__":
    unittest.main()
