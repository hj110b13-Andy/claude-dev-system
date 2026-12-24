#!/usr/bin/env python3
"""claude-dev-system 設定視窗（tkinter，Python 內建；Windows 之外用 `python installer/gui.py` 啟動）。

畫面只做三件事：顯示 gui_model.read_state() 讀到的真實狀態、讓使用者改表單、按「套用」時呼叫 gui_model.apply_form()。
所有邏輯在 installer/cds/gui_model.py（可測試）；這裡只有版面與事件。套用後一律重讀狀態，不信表單。
用法：python installer/gui.py [--claude-home 路徑]
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cds import appdir, commands, gui_model as gm, selftest, web  # noqa: E402
from cds.paths import FROZEN, REPO, Layout, claude_home, repo_version  # noqa: E402

MARK = {True: "✅", False: "❌", None: "⚠️"}
MODE_LABEL = {"fallback": "免費優先", "always": "一律用金鑰", "free": "只用免金鑰"}  # local.json keyMode ↔ 視窗文字
MODE_VALUE = {v: k for k, v in MODE_LABEL.items()}


# 0.49.0 使用者：「字體也很擠又不好看」「現在感覺太細了不清楚」。依序取第一個有裝的：
# Noto Sans TC Medium（思源黑體中等粗細，筆畫清楚、行距寬）→ Noto Sans TC → 微軟正黑體 UI（Windows 內建）。
# 不可寫死「Microsoft JhengHei」：這台實測 Tk 字型清單沒有它，會被換成細字型。
FONT_CHOICES = ("Noto Sans TC Medium", "Noto Sans TC", "Microsoft JhengHei UI", "Microsoft YaHei UI", "Segoe UI")
_FONT: list = []


def base_font_name() -> str:
    if not _FONT:
        try:
            import tkinter.font as tkfont
            have = set(tkfont.families())
        except (tk.TclError, RuntimeError):  # 還沒有 Tk 視窗
            return ""
        _FONT.append(next((f for f in FONT_CHOICES if f in have), ""))
    return _FONT[0]


# 0.49.0 配色（使用者：「整體視窗現在看起來很陽春」）：淺灰底、白色區塊、藍色重點
BG, CARD, FG, MUTED, ACCENT, ACCENT_DARK, BORDER = "#f3f5f8", "#ffffff", "#1f2933", "#5f6b7a", "#2563eb", "#1d4ed8", "#d5dbe3"


def apply_theme(root) -> None:
    """ttk 樣式的唯一來源。clam 主題才能自訂按鈕與框線顏色（Windows 預設 vista 主題不行）。"""
    name = base_font_name()
    base = (name, 10)
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    root.configure(bg=BG)
    root.option_add("*Font", base)
    # 元件預設白底（都在白色區塊裡）；頁面外框（標題列、按鈕列、捲動區）用 Page.* 灰底
    st.configure(".", background=CARD, foreground=FG, font=base, bordercolor=BORDER, focuscolor=ACCENT)
    st.configure("TFrame", background=CARD)
    st.configure("Page.TFrame", background=BG)
    st.configure("TLabel", background=CARD, foreground=FG, padding=(0, 2))
    st.configure("Page.TLabel", background=BG)
    st.configure("TLabelframe", background=CARD, bordercolor=BORDER, relief="solid", borderwidth=1)
    st.configure("TLabelframe.Label", background=CARD, foreground="#1e3a8a", font=(name, 12, "bold"), padding=(2, 0, 2, 4))
    st.configure("TButton", padding=(12, 5), background="#e9edf3", foreground=FG, bordercolor=BORDER, relief="flat")
    st.map("TButton", background=[("pressed", "#d3dae4"), ("active", "#dde3eb")], bordercolor=[("focus", ACCENT)])
    st.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", bordercolor=ACCENT, font=(name, 10, "bold"))
    st.map("Accent.TButton", background=[("pressed", ACCENT_DARK), ("active", ACCENT_DARK)], foreground=[("disabled", "#e5e7eb")])
    st.configure("TCheckbutton", background=CARD, padding=(2, 4), indicatorbackground="#ffffff", indicatorforeground=ACCENT)
    st.map("TCheckbutton", background=[("active", CARD)], indicatorbackground=[("selected", "#ffffff")])
    st.configure("TEntry", fieldbackground="#ffffff", bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, padding=(6, 4))
    st.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)])
    st.configure("TCombobox", fieldbackground="#ffffff", background="#e9edf3", bordercolor=BORDER, padding=(6, 3), arrowsize=14)
    st.map("TCombobox", fieldbackground=[("readonly", "#ffffff"), ("disabled", "#eef1f5")],  # 唯讀下拉在 clam 是灰底，看起來像不能用
           selectbackground=[("readonly", "#ffffff")], selectforeground=[("readonly", FG)], bordercolor=[("focus", ACCENT)])
    st.configure("TSpinbox", fieldbackground="#ffffff", bordercolor=BORDER, padding=(6, 3), arrowsize=12)
    st.configure("TSeparator", background=BORDER)
    st.configure("Vertical.TScrollbar", background="#cfd6df", troughcolor=BG, bordercolor=BG, arrowcolor=MUTED, gripcount=0)
    st.configure("Page.TCheckbutton", background=BG)
    _check_images(root, st)


def _check_images(root, st) -> None:
    """勾選框改成自己畫的圖：clam 主題打勾時畫「✕」，看起來像「不要」。未勾＝白底灰框；勾＝藍底白勾。"""
    n = 16

    def box(fill, border, tick):
        img = tk.PhotoImage(master=root, width=n + 6, height=n)  # 右邊 6 像素透明，文字不貼著框
        img.put(border, to=(0, 0, n, n))
        img.put(fill, to=(1, 1, n - 1, n - 1))
        if tick:  # 白色勾：左短右長，線寬 2
            for x, y in [(4, 8), (5, 9), (6, 10), (7, 11), (8, 10), (9, 9), (10, 8), (11, 7), (12, 6), (12, 5)]:
                img.put(tick, to=(x, y, x + 1, y + 2))
        return img
    off, on, dis = box("#ffffff", "#9aa5b1", None), box(ACCENT, ACCENT, "#ffffff"), box("#eef1f5", "#c3cad3", None)
    root._cds_check_imgs = (off, on, dis)  # 留住參照，不然圖會被回收
    try:
        st.element_create("CdsCheck.indicator", "image", off, ("disabled", dis), ("selected", on))
    except tk.TclError:
        return  # 同一個 Tk 已建過
    st.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
        ("CdsCheck.indicator", {"side": "left", "sticky": ""}),
        ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [("Checkbutton.label", {"sticky": "nswe"})]})]})])
class SmoothScroll:
    """網頁式平滑捲動（0.52.0）。使用者：「上下滾動還是怪怪的，就不能用得像網頁一樣順暢嗎?」——0.49.0 每格滾輪瞬間跳 60px，看起來一頓一頓。
    做法照瀏覽器：滾輪只把目標往前加，畫面用動畫每幀走剩餘距離的一部分（先快後慢）；動畫途中再滾就加長目標、從目前速度接著跑。
    Chromium：「when a new input event comes in when the previous animation is running, we match the current velocity」（issues.chromium.org/issues/40455155）。
    每幀走的比例依實際經過時間換算（電腦慢、一幀久，就走多一點），整段動畫時間不受重畫速度影響；下一幀的等待扣掉這幀已花的時間。
    canvas 要設 yscrollincrement=1（以像素捲動）。step 是純函式，方便測試。"""

    PX_PER_NOTCH = 60   # 每格滾輪（delta 120）的距離，與 0.49.0 相同
    FRAME_MS = 16       # 目標約 60fps
    EASE = 0.22         # 每 16ms 走剩餘距離的比例：約 150ms 走完 9 成

    def __init__(self, canvas, clock=None):
        self.canvas = canvas
        self.clock = clock or time.perf_counter
        self.left = 0.0   # 還沒捲完的像素（正＝往下）
        self.frac = 0.0   # 不足 1 像素的零頭，留到下一幀
        self.job = None
        self.last = 0.0

    @classmethod
    def ratio(cls, dt_ms: float) -> float:
        """經過 dt_ms 毫秒該走剩餘距離的多少比例（指數衰減，與幀率無關）。"""
        dt = max(1.0, min(100.0, dt_ms))
        return 1 - (1 - cls.EASE) ** (dt / cls.FRAME_MS)

    @classmethod
    def step(cls, left: float, frac: float, ratio: float | None = None) -> tuple[int, float, float]:
        """一幀：回 (這幀捲幾像素, 剩下的距離, 新的零頭)。剩不到半像素就收尾。"""
        if abs(left) < 0.5:
            return 0, 0.0, 0.0
        move = left * (cls.EASE if ratio is None else ratio)
        if abs(move) < 1:  # 尾段至少走 1px，不會拖很久
            move = 1.0 if left > 0 else -1.0
        move = max(-abs(left), min(abs(left), move))
        if abs(left - move) < 0.5:  # 最後一幀：剩下的連同零頭一次走完，否則每次捲動少 1px、越滾誤差越大
            return round(left + frac), 0.0, 0.0
        total = move + frac
        px = int(total)
        return px, left - move, total - px

    def wheel(self, delta: int):
        if self.left and (delta > 0) != (self.left < 0):  # 反方向滾：先停掉原本的動畫，跟瀏覽器一樣立刻轉向
            self.left, self.frac = 0.0, 0.0
        self.left += -delta / 120 * self.PX_PER_NOTCH
        if self.job is None:
            self.last = self.clock() - self.FRAME_MS / 1000  # 第一幀當作已過一幀，按下去立刻有反應
            self._tick()

    def _tick(self):
        self.job = None
        now = self.clock()
        px, self.left, self.frac = self.step(self.left, self.frac, self.ratio((now - self.last) * 1000))
        self.last = now
        if px:
            before = self.canvas.yview()
            self.canvas.yview_scroll(px, "units")
            if self.canvas.yview() == before:  # 已到頂或到底
                self.left, self.frac = 0.0, 0.0
                return
        if self.left:
            spent = (self.clock() - now) * 1000
            self.job = self.canvas.after(max(1, int(self.FRAME_MS - spent)), self._tick)


class SectionStack:
    """設定頁的版面：每一區是畫布上畫的「卡片」（白底、細框、粗體標題），內容分成一段或多段框架，每段各自是畫布上的一個項目，
    由這裡依序往下排（0.52.0）。
    原因（實測 2026-12-08）：整頁放在同一個大框架時，Tk 每捲一次要移動框架裡全部元件，捲一幀的耗時跟總元件數成正比
    （ttk 50／400／1600 個：4.9／12.6／50.7 ms；這台設定頁 396 個：37 ms，動畫只剩約 25fps）。拆成多個畫布項目後，
    完全捲出畫面的項目被畫布暫時隱藏、不參與移動（1600 個分 40 塊：5.3 ms）；只把同一框架裡的元件分組巢狀仍要 23.7 ms，
    所以元件多的區（金鑰 216 個、高 2047px）要再分段（part），卡片外框改畫在畫布上才接得起來。"""

    PAD_L, PAD_R = 16, 20             # 卡片與畫布左右的距離
    TOP, GAP_T, GAP_B, BOTTOM = 4, 10, 6, 12
    TITLE_PAD = (12, 8, 4)            # 標題左、上、下留白

    def __init__(self, canvas, on_width=None):
        self.canvas = canvas
        self.cards: list = []         # [{"title": 文字項目, "strip": 標題底色矩形, "box": 外框矩形, "parts": [(項目 id, 框架)]}]
        self.part_x: dict = {}
        self.heights: dict = {}
        self.job = None
        self.on_width = on_width
        canvas.bind("<Configure>", self._on_canvas)

    def card_width(self) -> int:
        return max(200, self.canvas.winfo_width() - self.PAD_L - self.PAD_R)

    def card(self, title: str) -> dict:
        c = self.canvas
        card = {"strip": c.create_rectangle(0, 0, 0, 0, fill=CARD, outline="", tags="sec"),
                "box": c.create_rectangle(0, 0, 0, 0, fill=CARD, outline=BORDER, tags="sec"),
                "title": c.create_text(0, 0, text=title, anchor="nw", fill="#1e3a8a", font=(base_font_name(), 12, "bold"),
                                       width=self.card_width() - 24, tags="sec"),
                "parts": []}
        self.cards.append(card)
        return card

    def part(self, card: dict, padding=(18, 12, 18, 14)) -> ttk.Frame:
        f = ttk.Frame(self.canvas, padding=padding)
        it = self.canvas.create_window(0, 0, window=f, anchor="nw", width=self.card_width() - 2, tags="sec")
        card["parts"].append((it, f))
        f.bind("<Configure>", lambda e, f=f: self._sized(f, e.height), add="+")
        self.schedule()
        return f

    def clear(self):
        for card in self.cards:
            for _it, f in card["parts"]:
                f.destroy()
        self.canvas.delete("sec")
        self.cards, self.part_x, self.heights = [], {}, {}

    def _sized(self, f, h):  # 捲動也會觸發 Configure（位置變），只有高度變了才重排
        if self.heights.get(f) != h:
            self.heights[f] = h
            self.schedule()

    def _on_canvas(self, _e=None):
        w = self.card_width()
        for card in self.cards:
            self.canvas.itemconfigure(card["title"], width=w - 24)
            for it, _f in card["parts"]:
                self.canvas.itemconfigure(it, width=w - 2)
        if self.on_width:
            self.on_width()
        self.schedule()

    def schedule(self):
        if self.job is None:
            self.job = self.canvas.after_idle(self.layout)

    def layout(self):
        self.job = None
        c, x0 = self.canvas, self.PAD_L
        x1 = x0 + self.card_width()
        tl, tt, tb = self.TITLE_PAD
        y = self.TOP
        for card in self.cards:
            y += self.GAP_T
            c.coords(card["title"], x0 + tl, y + tt)
            bb = c.bbox(card["title"])
            th = (bb[3] - bb[1]) if bb else 20
            c.coords(card["strip"], x0, y, x1, y + tt + th + tb)
            y += tt + th + tb
            top = y
            for it, f in card["parts"]:
                c.coords(it, x0 + 1, y + 1)
                self.part_x[f] = x0 + 1
                y += f.winfo_reqheight()  # reqheight 在段落被隱藏（捲出畫面）時也準
            c.coords(card["box"], x0, top, x1, y + 2)
            y += 2 + self.GAP_B
        c.configure(scrollregion=(0, 0, c.winfo_width(), y + self.BOTTOM))

    def x_in_section(self, w) -> int:
        """元件在畫布上的 x（相對位置相加，不用螢幕座標：捲出畫面的段落被隱藏時 winfo_rootx 不可靠）。"""
        x = 0
        while w is not None and w.master is not self.canvas:
            x += w.winfo_x()
            w = w.master
        return x + self.part_x.get(w, self.PAD_L)

    @staticmethod
    def align_columns(parts: list, cols) -> None:
        """同一區分成多段時，各段自己的網格欄寬不同步；取每欄在所有段裡最寬的元件，設成每段的最小欄寬，讓欄位對齊。"""
        need: dict = {}
        for p in parts:
            for w in p.grid_slaves():
                gi = w.grid_info()
                if int(gi.get("columnspan", 1)) != 1 or int(gi["column"]) not in cols:
                    continue
                padx = gi.get("padx", 0)
                vals = [int(v) for v in (padx if isinstance(padx, (tuple, list)) else str(padx).split())] or [0]
                pad = sum(vals) if len(vals) == 2 else vals[0] * 2  # 單一數字＝左右各一份
                need[int(gi["column"])] = max(need.get(int(gi["column"]), 0), w.winfo_reqwidth() + pad)
        for p in parts:
            for col, wd in need.items():
                p.columnconfigure(col, minsize=wd)


def _hide_subprocess_consoles():
    """Windows 視窗程式開 console 子程序（py、claude.cmd、pwsh、winget、pip…）會各閃一個黑色終端機；
    把 CREATE_NO_WINDOW 加進所有 Popen（subprocess.run／check_output 都走它）。只影響本程式開的子程序，輸出仍照常擷取。"""
    if sys.platform != "win32":
        return
    flag = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    orig = subprocess.Popen.__init__

    def init(self, *args, **kw):
        kw["creationflags"] = kw.get("creationflags", 0) | flag
        orig(self, *args, **kw)
    subprocess.Popen.__init__ = init  # type: ignore[method-assign]


_hide_subprocess_consoles()  # 要在下面第一個子程序（找系統 Python）之前：0.11.11 放在 main() 裡，開啟瞬間仍閃一個黑窗（使用者實測）
gm.refresh_path()
PY = gm.find_system_python()[0] if FROZEN else Path(sys.executable).as_posix()  # exe 模式：hook 與 pip 要用系統 Python，不是 exe


def _ensure_python():
    """視窗開著才裝的 Python／Claude Code／Deno：PATH 從登錄檔補回，PY 還是空的就重找。重新整理、安裝、套用前都先呼叫（0.14.2，新裝置實測）。"""
    global PY
    gm.refresh_path()
    if not PY:
        PY = gm.find_system_python()[0]
    return PY


class App:
    def __init__(self, root: tk.Tk, lay: Layout):
        self.root, self.lay = root, lay
        self.repo = appdir.effective_repo(lay)  # exe 模式：app/ 比內建新就用 app/
        self._stale_checked = False  # 開窗只檢查一次「上次是否舊安裝程式套用」（_auto_check_update）
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        self.state: dict = {}
        self.form: gm.Form = gm.Form()
        self.key_vars: dict[str, list[tk.StringVar]] = {}  # 0.48.0：每個名稱可多把，依序輪替
        self.key_frames: dict = {}
        self.key_dirty: dict[str, bool] = {}
        self.key_status: dict[str, tk.StringVar] = {}
        self.mode_vars: dict[str, tk.StringVar] = {}
        self.mode_boxes: dict = {}
        self.server_vars: dict[str, tk.BooleanVar] = {}
        self.env_vars: dict[str, tk.StringVar] = {}
        root.title("claude-dev-system 設定")
        root.minsize(980, 720)
        # 預設全視窗：排版寬鬆、字清楚（使用者要求）；Windows 用 zoomed，其他平台用螢幕尺寸
        try:
            root.state("zoomed")
        except tk.TclError:
            root.geometry(f"{root.winfo_screenwidth() - 40}x{root.winfo_screenheight() - 80}+20+20")
        apply_theme(root)
        self._build()
        self.refresh()
        root.protocol("WM_DELETE_WINDOW", self.on_close)  # 有未套用的變更時關閉要先問
        root.after(100, self._pump)
        root.after(1500, self._auto_check_update)  # 開窗後安靜檢查一次 GitHub 版本；有新版才問，連不上只記一行

    def _finish_close(self):
        """真的要關之前：舊的 .old.exe 還沒刪完就說明並問（是＝等刪完自動關；否＝直接關，下次開啟再刪；取消＝回視窗）。"""
        pend = sorted(p.name for p in getattr(self, "_old_exe_pending", set()))
        if pend and not getattr(self, "_old_exe_gave_up", False):
            ans = messagebox.askyesnocancel("舊的視窗程式還沒刪掉",
                                            f"{'、'.join(pend)} 還在（更新前的舊程式可能還在關閉中，檔案被鎖著）。" + chr(10) + chr(10)
                                            + "是＝等它刪完再自動關閉（最多 90 秒）" + chr(10) + "否＝直接關閉（檔案留著，下次開啟會再刪）" + chr(10) + "取消＝回到視窗")
            if ans is None:
                return
            if ans:
                self._close_when_cleaned = True
                self.sub_var.set(f"設定目錄：{self.lay.home}　等舊的視窗程式刪除完成後自動關閉…")
                return
        self.root.destroy()

    def start_old_exe_cleanup(self):
        """更新留下的 .old*.exe：舊程序要幾秒才完全結束（Tk 收尾＋PyInstaller 刪暫存夾），期間鎖著；背景每秒試一次、最多 90 秒，
        進度印在紀錄。視窗關閉時這條執行緒跟著結束，不會留在背景。"""
        olds = appdir.old_exe_files(Path(sys.executable))  # GU-11：與 appdir.cleanup_old_exe 共用同一份 glob 與刪除邏輯
        if not olds:
            return
        self._old_exe_pending = set(olds)
        self._old_exe_gave_up = False
        self._log(f"舊的視窗程式 {'、'.join(o.name for o in olds)} 等它完全關閉後自動刪除（最多 90 秒）…")

        def work():
            for _ in range(90):
                for o in appdir.delete_old_exes(list(self._old_exe_pending)):
                    self._old_exe_pending.discard(o)
                    self.q.put(("oldexe", ("deleted", o.name)))
                if not self._old_exe_pending:
                    self.q.put(("oldexe", ("done", "")))
                    return
                time.sleep(1)
            self.q.put(("oldexe", ("timeout", "、".join(o.name for o in self._old_exe_pending))))
        threading.Thread(target=work, daemon=True).start()

    def on_close(self):
        if self.busy and self.busy_what == "讀取狀態（偵測環境）":  # 只是在讀，關掉沒有副作用
            self._finish_close()
            return
        if self.busy:  # 套用是多步驟（local.json → install → 門檻），中途砍掉會留半套狀態：做完才能關
            messagebox.showinfo("關閉", "有工作正在執行（套用／安裝／測試），請等它跑完再關閉。")
            return
        try:
            ch = gm.diff(self.state, self._collect())
        except Exception as e:  # noqa: BLE001
            if not messagebox.askyesno("關閉", f"表單有誤（{e}），無法判斷是否有未套用的變更。要放棄並關閉嗎？"):
                return
            ch = []
        if ch:
            ans = messagebox.askyesnocancel("有未套用的變更", f"有 {len(ch)} 項變更還沒套用：\n\n" + "\n".join("• " + c.text for c in ch[:12])
                                            + ("\n…" if len(ch) > 12 else "") + "\n\n要先套用嗎？\n是＝套用後關閉　否＝放棄變更關閉　取消＝回到視窗")
            if ans is None:
                return
            if ans:
                self.do_apply(close_after=True)  # GU-06：旗標只在套用工作真的啟動後才設，不再跨呼叫殘留
                return
        self._finish_close()

    # ---------- 版面 ----------
    def _build(self):
        r = self.root
        top = ttk.Frame(r, padding=(12, 10, 12, 6), style="Page.TFrame")
        top.pack(fill="x")
        self.title_var = tk.StringVar()
        ttk.Label(top, textvariable=self.title_var, font=(base_font_name(), 13, "bold"), foreground="#1e3a8a", style="Page.TLabel").pack(side="left")
        sub = ttk.Frame(r, padding=(12, 0, 12, 4), style="Page.TFrame")  # 第二列：設定目錄與提醒，不跟右邊的按鈕擠同一列（使用者截圖：按鈕被擠出畫面）
        sub.pack(fill="x")
        self.sub_var = tk.StringVar()
        ttk.Label(sub, textvariable=self.sub_var, foreground="#8a4b00", wraplength=1400, justify="left", style="Page.TLabel").pack(side="left")
        ttk.Button(top, text="重新整理（重讀狀態）", command=self.refresh).pack(side="right")
        ttk.Button(top, text="檢查（verify）", command=self.do_verify).pack(side="right", padx=4)
        ttk.Button(top, text="自我測試（快測 3 題／全部 11 題）", command=self.do_selftest).pack(side="right", padx=4)
        ttk.Button(top, text="檢查更新", command=self.do_check_update).pack(side="right", padx=4)
        ttk.Button(top, text="功能總覽", command=self.do_whats_new).pack(side="right", padx=4)

        body = ttk.Frame(r, style="Page.TFrame")
        body.pack(fill="both", expand=True)
        canvas = tk.Canvas(body, highlightthickness=0, bg=BG, yscrollincrement=1)  # 以像素捲動才平順
        vsb = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        # 各區直接放在畫布上（見 SectionStack）；self.inner 是區塊的父元件＝畫布本身。
        # 內容區寬度跟著視窗，長文字才會在視窗內換行而不是被截掉；版面變動後重算每個說明文字的換行寬
        self.inner = canvas
        self.notes: list = []
        self.stack = SectionStack(canvas, on_width=self._fit_notes)
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.canvas = canvas
        self.smooth = SmoothScroll(canvas)

        def wheel(e):  # 只在滑鼠位於上方設定區時捲動；在底下的紀錄區滾輪不影響上面
            w = e.widget
            while w is not None:
                if w is self.canvas or w is self.inner:
                    self._wheel(e.delta)
                    return
                w = getattr(w, "master", None)
        r.bind_all("<MouseWheel>", wheel)

        bottom = ttk.Frame(r, padding=(12, 8, 12, 10), style="Page.TFrame")
        bottom.pack(fill="x")
        # 「將變更」區：淡黃底＋邊框和上面的設定區分開；標題一行，每項變更各一行（使用者回饋：擠在一行太亂）
        dbox = tk.Frame(bottom, bg="#fff6d6", highlightbackground="#e0b400", highlightthickness=2, padx=8, pady=6)
        dbox.pack(fill="x", pady=(0, 4))
        self.diff_var = tk.StringVar(value="將變更：無")
        tk.Label(dbox, textvariable=self.diff_var, bg="#fff6d6", fg="#7a5200", font=(base_font_name(), 11, "bold"), anchor="w", justify="left").pack(fill="x")
        self.diff_text = tk.Text(dbox, height=1, wrap="word", bg="#fff6d6", fg="#333", relief="flat", font=(base_font_name(), 11), state="disabled", cursor="arrow")
        self.diff_text.pack(fill="x")
        self.diff_text.bind("<MouseWheel>", lambda e: (self.diff_text.yview_scroll(-int(e.delta / 120), "units"), "break")[1])
        btns = ttk.Frame(bottom, style="Page.TFrame")
        btns.pack(fill="x", pady=4)
        self.apply_btn = ttk.Button(btns, text="套用", command=self.do_apply, style="Accent.TButton")
        self.apply_btn.pack(side="left")
        ttk.Button(btns, text="取消（恢復成目前狀態）", command=self.refresh).pack(side="left", padx=4)
        ttk.Button(btns, text="全部啟用", command=lambda: self.set_preset(True)).pack(side="left", padx=4)
        ttk.Button(btns, text="全部關閉", command=lambda: self.set_preset(False)).pack(side="left", padx=4)
        ttk.Button(btns, text="匯出設定", command=self.do_export).pack(side="left", padx=4)
        ttk.Button(btns, text="匯入設定", command=self.do_import).pack(side="left", padx=4)
        ttk.Button(btns, text="備份／還原", command=self.do_backups).pack(side="left", padx=4)
        ttk.Button(btns, text="解除安裝", command=self.do_uninstall).pack(side="right")
        self.log = tk.Text(bottom, height=7, wrap="word", state="disabled", font=("Consolas", 10), bg="#ffffff", fg=FG, relief="solid", bd=1,
                           highlightthickness=0, padx=8, pady=6, spacing1=2)
        self.log.pack(fill="x")
        self.log.bind("<MouseWheel>", lambda e: (self.log.yview_scroll(-int(e.delta / 120), "units"), "break")[1])

    def _wheel(self, delta: int):
        self.smooth.wheel(delta)

    def _section(self, title: str) -> ttk.Frame:
        """每一區：白色區塊＋細框線、粗體大標、區內留白加大（0.49.0 改版：原本灰底＋分隔線，使用者覺得陽春）。
        0.52.0 起卡片畫在畫布上、回傳的是內容段落（見 SectionStack）；元件很多的區用 stack.part 再分段。"""
        return self.stack.part(self.stack.card(title))

    def _flow(self, parent, pady):
        """一橫列放不下就自動換行的容器：items 是一組一組不可拆開的元件（每組是一個 Frame 或單一元件），
        寬度不夠就把整組移到下一列，不會被視窗右邊切掉。回傳容器；用 flow_add(容器, 元件) 加入。"""
        f = ttk.Frame(parent); f.pack(anchor="w", fill="x", pady=pady)
        f._flow_items, f._flow_layout = [], None
        f.bind("<Configure>", lambda e, fr=f: self._reflow(fr))
        return f

    def _flow_add(self, f, w):
        f._flow_items.append(w)
        f._flow_layout = None
        f.after_idle(lambda: self._reflow(f))
        return w

    def _reflow(self, f):
        width = f.winfo_width()
        if width <= 1:
            return
        sizes = [(w.winfo_reqwidth() + 10, w.winfo_reqheight()) for w in f._flow_items]
        pos, x, y, rowh = [], 0, 0, 0
        for need, h in sizes:
            if x and x + need > width:
                y, x, rowh = y + rowh + 2, 0, 0
            pos.append((x, y)); x += need; rowh = max(rowh, h)
        total_h = y + rowh
        key = (tuple(pos), total_h)
        if key == f._flow_layout:
            return
        f._flow_layout = key
        for w, (px, py) in zip(f._flow_items, pos):  # 用 place 絕對定位：grid 的欄寬會被不同列互相撐開
            w.place(x=px, y=py)
        f.configure(height=total_h)

    def _no_wheel_change(self, w):
        """下拉選單與數字框：滾輪只捲頁面，不改值（使用者回饋：滾輪會不小心改設定）。"""
        w.bind("<MouseWheel>", lambda e: (self._wheel(e.delta), "break")[1])
        return w

    def _note(self, parent, text, wrap=420, **grid):
        """說明文字：先給一個估計寬度，版面算好後由 _fit_notes() 依實際剩餘寬度重設換行寬，確保不被截掉。"""
        lb = ttk.Label(parent, text=text, foreground="#555", wraplength=wrap, justify="left")
        lb.grid(**grid)
        self.notes.append(lb)
        return lb

    def _fit_notes(self, _e=None):
        if getattr(self, "_fit_job", None):
            self.root.after_cancel(self._fit_job)
        self._fit_job = self.root.after(60, self._fit_notes_now)

    def _fit_notes_now(self):
        self._fit_job = None
        try:
            self.root.update_idletasks()  # 先讓版面定位，rootx 才準
            right = self.canvas.winfo_width() - 56  # 留出捲軸與邊框，字不貼邊
            changed = False
            for lb in self.notes:
                if not lb.winfo_exists():
                    continue
                avail = right - self.stack.x_in_section(lb)
                if avail > 0 and abs(int(lb.cget("wraplength")) - avail) > 8:
                    lb.configure(wraplength=max(140, avail))
                    changed = True
            if changed:  # 捲出畫面的區塊高度變了不會收到 Configure，這裡主動重排
                self.root.update_idletasks()
                self.stack.layout()
        except tk.TclError:
            pass

    def _rebuild(self):
        self.stack.clear()
        self.notes = []
        s, f = self.state, self.form
        self.key_vars.clear(); self.key_frames.clear(); self.key_dirty.clear(); self.key_status.clear(); self.mode_vars.clear(); self.mode_boxes.clear(); self.server_vars.clear(); self.env_vars.clear()
        src = "執行檔內建" if (FROZEN and self.repo == REPO) else ("已下載的 app/" if self.repo != REPO else "原始碼 repo")
        warn = "　⚠️ 來源比已安裝舊：按「檢查更新」下載後再套用（這台已安裝的仍是新的，功能不受影響）" if gm.source_older(s) else ""
        self.title_var.set(f"來源 v{s['repo_version']}（{src}）　已安裝：{('v' + s['version']) if s['installed'] else '尚未安裝'}")
        self.sub_var.set(f"設定目錄：{self.lay.home}{warn}")

        # 環境
        ev = list(s["env"].values())
        env = self._section(f"環境（每次開啟實際偵測）　共 {len(ev)} 項：✅ {sum(1 for x in ev if x.ok is True)}　⚠️ {sum(1 for x in ev if x.ok is None)}　❌ {sum(1 for x in ev if x.ok is False)}")
        for i, (k, it) in enumerate(s["env"].items()):
            lb = ttk.Label(env, text=f"{MARK[it.ok]} {it.detail}", wraplength=1000, justify="left")
            lb.grid(row=i, column=0, sticky="w")
            self.notes.append(lb)  # 讓換行寬跟著視窗（ffmpeg 長路徑原本在寬螢幕也提早斷行）
            btn = gm.install_button(it.action, bool(s["env"].get("winget") and s["env"]["winget"].ok))
            if btn and btn[0] == "install":
                ttk.Button(env, text=btn[1], command=lambda a=it.action: self.do_install(a)).grid(row=i, column=1, sticky="e", padx=4)
            elif btn:
                ttk.Button(env, text="開下載頁", command=lambda u=btn[1]: webbrowser.open(u)).grid(row=i, column=1, sticky="e", padx=4)
        env.columnconfigure(0, weight=1)

        # 核心
        core = self._section("核心（規則、skill）——安裝後永遠啟用　設定：用量守門、查證守門、用量門檻、背景任務巡檢、記憶體門檻、專案自動化與健康檢查")
        ttk.Label(core, text=f"{MARK[s['installed']]} {'已安裝' if s['installed'] else '尚未安裝（按套用會安裝）'}").pack(anchor="w")
        self.notes.append(ttk.Label(core, text=gm.TOOL_DESC["core"], foreground="#555", wraplength=900, justify="left")); self.notes[-1].pack(anchor="w")
        self.guard_var = tk.BooleanVar(value=f.usage_guard)
        ttk.Checkbutton(core, text=f"hook 總開關（用量守門、查證守門、專案自動化、壓縮後重新開工、agent 守門都靠它；關掉＝8 個事件全部不註冊。用量提醒到門檻才出現；目前 settings.json：{'已註冊' if s['hooks']['usage_guard'] else '未註冊'}）",
                        variable=self.guard_var, command=self.update_diff).pack(anchor="w")
        self.ualert_var = tk.BooleanVar(value=f.usage_alert)
        ttk.Checkbutton(core, text="用量門檻提醒（5 小時／7 天用量到下方門檻時提醒收尾；只關這項不影響其他 hook 功能）",
                        variable=self.ualert_var, command=self.update_diff).pack(anchor="w")
        self.sguard_var = tk.BooleanVar(value=f.source_guard)
        ttk.Checkbutton(core, text="查證守門 hook（回覆結束時檢查：問答題的回覆含年份／數字卻沒附來源，就在你下一則訊息時提醒 Claude；不會在原回答下面補一段；程式工作與純概念不檢查）",
                        variable=self.sguard_var, command=self.update_diff).pack(anchor="w")
        thf = self._flow(core, 4)  # 0.22.0：這三列在視窗寬 980 時說明文字被右邊切掉，改用自動換行容器
        th = ttk.Frame(thf); self._flow_add(thf, th)
        ttk.Label(th, text="門檻：5 小時 ≥").pack(side="left")
        self.five_var = tk.StringVar(value=str(f.thresholds["fiveHour"]))
        self.seven_var = tk.StringVar(value=str(f.thresholds["sevenDay"]))
        self._no_wheel_change(ttk.Spinbox(th, from_=1, to=100, width=5, textvariable=self.five_var, command=self.update_diff)).pack(side="left")
        ttk.Label(th, text="%　7 天 ≥").pack(side="left")
        self._no_wheel_change(ttk.Spinbox(th, from_=1, to=100, width=5, textvariable=self.seven_var, command=self.update_diff)).pack(side="left")
        ttk.Label(th, text="%").pack(side="left")
        self._flow_add(thf, ttk.Label(thf, text="（這是全域值；專案若有自己的 .claude/dispatch-config.json，該專案以它為準）", foreground="#555"))
        for v in (self.five_var, self.seven_var):
            v.trace_add("write", lambda *a: self.update_diff())
        tc = f.task_check
        tcw = self._flow(core, 4)
        tcf = ttk.Frame(tcw); self._flow_add(tcw, tcf)
        self.tc_var = tk.BooleanVar(value=bool(tc.get("enabled")))
        ttk.Checkbutton(tcf, text="背景任務巡檢：有背景任務或 agent 在跑時，每", variable=self.tc_var, command=self.update_diff).pack(side="left")
        self.tc_min_var = tk.StringVar(value=str(int(tc.get("minutes", gm.DEFAULT_TASK_CHECK["minutes"]))))
        self._no_wheel_change(ttk.Spinbox(tcf, from_=1, to=120, width=5, textvariable=self.tc_min_var, command=self.update_diff)).pack(side="left")
        ttk.Label(tcf, text="分鐘自動檢查一次所有任務").pack(side="left")
        self._flow_add(tcw, ttk.Label(tcw, text="（結束或出錯就處理；全部結束就停；沒有任務時不會跑）"))
        self.tc_min_var.trace_add("write", lambda *a: self.update_diff())
        sbf = self._flow(core, 4)
        self._flow_add(sbf, ttk.Label(sbf, text="派出的 agent："))
        self.sb_vars = {k: tk.BooleanVar(value=bool(f.sub_brief.get(k, gm.DEFAULT_SUB_BRIEF[k]))) for k in gm.DEFAULT_SUB_BRIEF}
        for k, txt in (("enabled", "開工時自動補上語言、工作目錄與分支、記憶路徑、核對清單"),
                       ("guard", "交報告時核對（語言、數字出處、記憶、分支），不合格退回一次")):
            self._flow_add(sbf, ttk.Checkbutton(sbf, text=txt, variable=self.sb_vars[k], command=self.update_diff))
        mgw = self._flow(core, 4)
        mgf = ttk.Frame(mgw); self._flow_add(mgw, mgf)
        ttk.Label(mgf, text="重型工作記憶體門檻（GB）：").pack(side="left")
        self.mem_var = tk.StringVar(value=f"{float(f.mem_gb):g}")
        lo, hi = gm.MEM_GB_RANGE
        self._no_wheel_change(ttk.Spinbox(mgf, from_=lo, to=hi, increment=0.5, width=5, textvariable=self.mem_var, command=self.update_diff)).pack(side="left")
        self._flow_add(mgw, ttk.Label(mgw, text=f"（{lo:g}～{hi:g}；回測、全套測試、build、影片轉逐字稿開跑前可用記憶體低於此值就等最多 10 分鐘，仍不足不跑、登記延後清單）",
                                      foreground="#555"))
        self.mem_var.trace_add("write", lambda *a: self.update_diff())
        pa = f.project_auto
        paf = self._flow(core, (4, 0))
        self.pa_vars = {k: tk.BooleanVar(value=bool(pa.get(k, gm.DEFAULT_PROJECT_AUTO[k]))) for k in gm.PA_BOOL_KEYS}
        self.pa_int_vars = {k: tk.StringVar(value=str(int(pa.get(k, gm.DEFAULT_PROJECT_AUTO[k])))) for k in gm.PA_INT_KEYS}
        self._flow_add(paf, ttk.Label(paf, text="專案自動化："))
        for k, txt in (("autoInit", "新專案自動立規矩"), ("autoAudit", "舊專案自動盤點"), ("autoRefactor", "達門檻不問直接重整（預設關，會問一次）")):
            self._flow_add(paf, ttk.Checkbutton(paf, text=txt, variable=self.pa_vars[k], command=self.update_diff))
        thr = ttk.Frame(paf)
        ttk.Label(thr, text="專案門檻：原始碼 ≥").pack(side="left")
        self._no_wheel_change(ttk.Spinbox(thr, from_=1, to=999, width=5, textvariable=self.pa_int_vars["minSourceFiles"], command=self.update_diff)).pack(side="left")
        ttk.Label(thr, text="個檔或是 git 專案才算").pack(side="left")
        self._flow_add(paf, thr)
        paf2 = self._flow(core, (2, 0))
        self._flow_add(paf2, ttk.Label(paf2, text="　　　　　　"))
        for k, txt in (("alignOnUpdate", "全域系統升版後，第一則提示列出專案要配合的優化"), ("verifySkill", "有畫面的專案沒有驗證 skill 時提醒建立")):
            self._flow_add(paf2, ttk.Checkbutton(paf2, text=txt, variable=self.pa_vars[k], command=self.update_diff))
        hcf = self._flow(core, (2, 0))
        self._flow_add(hcf, ttk.Label(hcf, text="專案健康檢查（0＝不檢查）："))
        for k, pre, post in (("staleFiles", "盤點後改過 >", "檔要重盤"), ("claudeMdMaxLines", "　CLAUDE.md >", "行"),
                             ("claudeMdMaxKB", "或 >", "KB 要瘦身"), ("progressMaxLines", "　交接紀錄 >", "行"),
                             ("progressMaxKB", "或 >", "KB"), ("newSessionAfterCompactions", "　壓縮滿", "次或"),
                             ("newSessionContextK", "對話滿", "千 token 建議開新對話")):
            grp = ttk.Frame(hcf)
            ttk.Label(grp, text=pre).pack(side="left")
            self._no_wheel_change(ttk.Spinbox(grp, from_=0, to=9999, width=5, textvariable=self.pa_int_vars[k], command=self.update_diff)).pack(side="left")
            ttk.Label(grp, text=post).pack(side="left")
            self._flow_add(hcf, grp)
        for v in self.pa_int_vars.values():
            v.trace_add("write", lambda *a: self.update_diff())
        self.notes.append(ttk.Label(core, text=gm.TOOL_DESC["project_auto"], foreground="#555", wraplength=900, justify="left")); self.notes[-1].pack(anchor="w")
        uf = ttk.Frame(core); uf.pack(anchor="w", fill="x", pady=(6, 0))
        self.usage_var = tk.StringVar(value=s.get("usage", {}).get("text", ""))
        self.notes.append(ttk.Label(uf, textvariable=self.usage_var, wraplength=800, justify="left")); self.notes[-1].pack(side="left")
        ttk.Button(uf, text="重新讀取用量", command=self.do_usage).pack(side="left", padx=8)

        # claude.ai 同步 skill（0.39.0）
        sk = s.get("skills") or {"managed": True, "items": {}}
        skf = self._section("claude.ai 同步 skill——每場對話都會列出名稱與說明，設成「只列名稱」可省固定成本、功能照樣能點名使用")
        self.skm_var = tk.BooleanVar(value=f.skill_managed)
        ttk.Checkbutton(skf, text="由安裝器依建議自動設定（新電腦與每次更新都套用；你在下面改過的不會被改回）",
                        variable=self.skm_var, command=self.update_diff).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        self.sk_vars = {}
        labels = [gm.SKILL_MODE_LABEL[m] for m in gm.SKILL_MODES]
        for i, (n, it) in enumerate(sk["items"].items(), start=1):
            short = n.replace(gm.SKILL_PREFIX, "")
            v = tk.StringVar(value=gm.SKILL_MODE_LABEL.get(f.skill_modes.get(n, it["value"]), labels[0]))
            self.sk_vars[n] = v
            ttk.Label(skf, text=short).grid(row=i, column=0, sticky="w", padx=(0, 12))
            cb = ttk.Combobox(skf, values=labels, textvariable=v, state="readonly", width=18)
            self._no_wheel_change(cb).grid(row=i, column=1, sticky="w", padx=(0, 8))
            cb.bind("<<ComboboxSelected>>", lambda e: self.update_diff())
            hint = it["label"] + (f"（建議：{gm.SKILL_MODE_LABEL[it['default']]}）" if it.get("default") else "（建議：完整）")
            ttk.Label(skf, text=hint, foreground="#555", wraplength=1000, justify="left").grid(row=i, column=2, sticky="w")
        if not sk["items"]:
            ttk.Label(skf, text="這台沒有從 claude.ai 同步下來的 skill（沒有用 claude.ai 帳號登入 Claude Code，或帳號沒啟用任何 skill）", foreground="#555").grid(row=1, column=0, columnspan=3, sticky="w")
        self.notes.append(ttk.Label(skf, text="完整＝Claude 看得到名稱與說明，會自己判斷何時用；只列名稱＝只看得到名稱，你點名（例如「用 docx skill」）照樣能用，但比較不會主動想到；"
                                              "關閉＝Claude 完全看不到。設定寫在 ~/.claude/settings.json 的 skillOverrides（會先備份），正在跑的對話也立即生效。",
                                    foreground="#555", wraplength=900, justify="left"))
        self.notes[-1].grid(row=len(sk["items"]) + 2, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # 聯網
        srv = s["web"]["servers"]
        script = s["web"].get("transport", "script") == "script"
        ready = set(s["web"].get("script_servers") or [])
        if script:  # 0.30.1：預設不註冊 MCP，改由 tools/websearch.py 用到才呼叫；「未註冊」是正常的，不要讓人誤會
            webf = self._section(f"聯網來源（tools/websearch.py 用到才呼叫，不註冊 MCP ＋ WebSearch 上限）　共 {len(srv)} 個服務：目前開啟 {sum(1 for x in srv.values() if x['wanted'])}、腳本可用 {sum(1 for n in srv if n in ready)}；環境變數 {len(s['web']['env_defaults'])} 個")
        else:
            webf = self._section(f"聯網來源（免金鑰搜尋／文件 MCP ＋ WebSearch 上限）　共 {len(srv)} 個 MCP：目前開啟 {sum(1 for x in srv.values() if x['wanted'])}、已註冊 {sum(1 for x in srv.values() if x['registered'])}；環境變數 {len(s['web']['env_defaults'])} 個")
        self.web_var = tk.BooleanVar(value=f.web_enabled)
        ttk.Checkbutton(webf, text="啟用聯網來源", variable=self.web_var, command=self.update_diff).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        row = 1
        for n, sv in s["web"]["servers"].items():  # 每個 MCP 兩列：名稱＋功能、狀態＋工具（原本塞一行會被擠到最右邊、工具名從中間斷行）
            var = tk.BooleanVar(value=f.servers.get(n, sv["wanted"]))
            self.server_vars[n] = var
            if script or sv.get("script_only"):
                st = ("腳本可用（不註冊 MCP，用到才呼叫）" if n in ready else "未啟用（勾選並套用後腳本即可使用）")
                st += "＋金鑰版" if (n + "-key") in ready else ("（純免費服務，沒有金鑰機制）" if not sv["keyable"] else "")
                self._note(webf, gm.MCP_DESC.get(n, ""), wrap=900, row=row, column=1, sticky="w", padx=8)
                ttk.Checkbutton(webf, text=n, variable=var, command=self.update_diff, width=12).grid(row=row, column=0, sticky="nw")
                self._note(webf, f"狀態：{st}　　工具：{', '.join(sv['tools'])}", wrap=900, row=row + 1, column=1, sticky="w", padx=8, pady=(0, 8))
                row += 2
                continue
            st = "已註冊" if sv["registered"] else "未註冊"
            if sv["key_registered"]:
                st += "＋金鑰版"
            elif not sv["keyable"]:
                st += "（純免費服務，沒有金鑰機制）"
            elif sv["registered"]:
                st += "（免金鑰版；填金鑰後會多註冊金鑰版）"
            ttk.Checkbutton(webf, text=n, variable=var, command=self.update_diff, width=12).grid(row=row, column=0, sticky="nw")
            self._note(webf, gm.MCP_DESC.get(n, ""), wrap=900, row=row, column=1, sticky="w", padx=8)
            self._note(webf, f"狀態：{st}　　工具：{', '.join(sv['tools'])}", wrap=900, row=row + 1, column=1, sticky="w", padx=8, pady=(0, 8))
            row += 2
        ef = ttk.Frame(webf)  # env 列自己一個格線，長變數名不會把上面 MCP 的欄位撐開
        ef.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Label(ef, text="環境變數（寫進 settings.json 的 env）", font=("", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        erow = 1
        for k, dv in s["web"]["env_defaults"].items():
            var = tk.StringVar(value=f.env.get(k, dv))
            self.env_vars[k] = var
            var.trace_add("write", lambda *a: self.update_diff())
            ttk.Label(ef, text=k).grid(row=erow, column=0, sticky="w")
            ent = ttk.Entry(ef, textvariable=var, width=12)
            ent.grid(row=erow, column=1, sticky="w", padx=8)
            if k in gm.ENV_READONLY:  # 編碼設定固定值，只顯示不可改（使用者回饋：不知道該填什麼）
                ent.state(["readonly"])
                desc = f"{gm.ENV_DESC.get(k, '')}；固定值，不可改；目前 settings.json：{s['web']['env'].get(k) or '未寫入'}"
            else:
                desc = f"{gm.ENV_DESC.get(k, '')}；預設 {dv}；目前 settings.json：{s['web']['env'].get(k) or '未寫入'}"
            self._note(ef, desc, wrap=900, row=erow + 1, column=0, columnspan=2, sticky="w", padx=(24, 0), pady=(0, 6))
            erow += 2
        webf.columnconfigure(1, weight=1)

        # 影片
        pk0 = s["video"]["packages"]
        vf = self._section(f"影片來源（YouTube／網路影片／本機 mp4）　套件 {sum(1 for v in pk0.values() if v is not None)}/{len(pk0)} 已裝")
        self.notes.append(ttk.Label(vf, text=gm.TOOL_DESC["video"], foreground="#555", wraplength=900, justify="left")); self.notes[-1].grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.video_var = tk.BooleanVar(value=f.video_enabled)
        ttk.Checkbutton(vf, text="啟用影片來源（pip 裝 yt-dlp、youtube-transcript-api）", variable=self.video_var, command=self.update_diff).grid(row=0, column=0, sticky="w")
        pk = s["video"]["packages"]
        self._note(vf, "套件：" + "、".join(f"{m} {MARK[v is not None]}" for m, v in pk.items()), wrap=500, row=0, column=1, sticky="w", padx=8)
        ttk.Label(vf, text="下載資料夾（使用者說要存檔時；空白＝~/Downloads）").grid(row=1, column=0, sticky="w")
        self.dl_var = tk.StringVar(value=f.download_dir)
        self.dl_var.trace_add("write", lambda *a: self.update_diff())
        ttk.Entry(vf, textvariable=self.dl_var, width=40).grid(row=1, column=1, sticky="w", padx=8)
        ttk.Button(vf, text="瀏覽…", command=self.pick_dir).grid(row=1, column=2, sticky="w")

        # 開發工具（0.41.0）
        dv = s.get("devtools") or {"enabled": False, "markitdown": None, "lsp": {}}
        df = self._section(f"開發工具（markitdown＋LSP 外掛）　markitdown {MARK[dv['markitdown'] is not None]}；語言伺服器 "
                           f"{sum(1 for v in dv['lsp'].values() if v)}/{len(dv['lsp'])} 在 PATH")
        self.notes.append(ttk.Label(df, text=gm.TOOL_DESC["devtools"], foreground="#555", wraplength=900, justify="left")); self.notes[-1].grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.devtools_var = tk.BooleanVar(value=f.devtools_enabled)
        ttk.Checkbutton(df, text="啟用開發工具（pip 裝 markitdown；有 npm 時補語言伺服器並裝 pyright-lsp、typescript-lsp）", variable=self.devtools_var, command=self.update_diff).grid(row=0, column=0, sticky="w")
        self._note(df, "語言伺服器：" + ("、".join(f"{b} {MARK[v]}" for b, v in dv["lsp"].items()) or "（無）"), wrap=500, row=0, column=1, sticky="w", padx=8)

        # 金鑰
        kcard = self.stack.card(f"金鑰（存本機 local.json，不進 repo；框內是目前的值，改了才會更新；搜尋類預設「免費優先」）　共 {len(s['keys'])} 種：已設定 {sum(1 for k in s['keys'].values() if k['present'])}、未設定 {sum(1 for k in s['keys'].values() if not k['present'])}")
        # 每種金鑰一段（SectionStack.part），捲動時看不到的段落不參與移動；各段欄寬最後用 align_columns 對齊
        kf = self.stack.part(kcard, padding=(18, 12, 18, 4))
        kparts = [kf]
        hdr = ("", 9, "bold")
        ttk.Label(kf, text="名稱", font=hdr).grid(row=0, column=0, sticky="w")
        ttk.Label(kf, text="狀態", font=hdr).grid(row=0, column=1, sticky="w")
        ttk.Label(kf, text="金鑰值（可多把，依序輪替）　　　　　　　　　　　　　　　帳號備註（每把各自填：用哪個帳號申請的）", font=hdr).grid(row=0, column=2, sticky="w")
        ttk.Label(kf, text="模式", font=hdr).grid(row=0, column=5, sticky="w")
        self.key_orig: dict[str, list[str]] = {}
        self.note_vars: dict[str, list[tk.StringVar]] = {}  # 0.48.1：與 key_vars[n] 同長度、同順序
        self.note_orig: dict[str, list[str]] = {}
        for idx, (n, k) in enumerate(s["keys"].items()):
            kf = self.stack.part(kcard, padding=(18, 0, 18, 0))
            kparts.append(kf)
            kf.columnconfigure(7, weight=1)
            i = 0  # 每個名稱兩列：第一列欄位，第二列整寬說明（右側窄欄會把說明擠成一個字一行）
            ttk.Label(kf, text=f"{k['label']}（{n}）").grid(row=i, column=0, sticky="nw", pady=(2, 0))
            vals = list(k.get("values") or [])
            self.key_status[n] = tk.StringVar(value=self._key_status_text(vals, vals))
            ttk.Label(kf, textvariable=self.key_status[n], width=14).grid(row=i, column=1, sticky="nw", pady=(2, 0))
            self.key_orig[n] = vals
            self.key_dirty[n] = False
            lf = ttk.Frame(kf); lf.grid(row=i, column=2, sticky="nw", padx=4)  # 不跨欄：Tk 不會把寬度分給空欄，跨欄時右邊的按鈕會被裁掉
            self.key_frames[n] = lf
            self.key_vars[n] = [tk.StringVar(value=v) for v in (vals or [""])]
            accts = list(k.get("accounts") or [])
            self.note_orig[n] = accts
            self.note_vars[n] = [tk.StringVar(value=accts[j] if j < len(accts) else "") for j in range(len(self.key_vars[n]))]
            self._render_key_rows(n)
            if k["mode"]:
                mv = tk.StringVar(value=MODE_LABEL.get(f.key_modes.get(n, k["mode"]), "免費優先") if k["present"] else "免費優先")
                self.mode_vars[n] = mv
                cb = self._no_wheel_change(ttk.Combobox(kf, textvariable=mv, values=list(MODE_LABEL.values()), width=11, state="readonly"))
                cb.grid(row=i, column=5, sticky="nw", pady=(2, 0))
                cb.bind("<<ComboboxSelected>>", lambda e: self.update_diff())
                self.mode_boxes[n] = cb
                if not k["present"]:  # 沒金鑰就沒有「一律用金鑰」可選
                    cb.state(["disabled"])
            else:
                ttk.Label(kf, text="只能用金鑰", foreground="#555").grid(row=i, column=5, sticky="nw", pady=(4, 0))
            ttk.Button(kf, text="註冊網頁", width=8, command=lambda u=k["url"]: webbrowser.open(u)).grid(row=i, column=6, padx=4, sticky="n")
            self._note(kf, k["note"], wrap=900, row=i + 1, column=0, columnspan=8, sticky="w", padx=(24, 0), pady=(0, 6))
        kf = self.stack.part(kcard, padding=(18, 0, 18, 14))
        kparts.append(kf)
        self.key_parts = kparts
        self._align_keys()
        self._note(kf, "多把金鑰：免金鑰版先用，再依序用第 1、2…把，同一家全部不能用才換別家；Gemini 是「最高等模型 × 每把金鑰」都用完才降一級（額度以 Google 專案計算，同一專案的多把金鑰共用額度，要不同專案才有用）；MCP 只帶第一把，其餘由 websearch.py 輪替；「只能用金鑰」＝此服務沒有免金鑰版；「免費優先」＝免金鑰版與金鑰版並存、撞限流才用金鑰（沒填金鑰時不可選）；「只用免金鑰」＝金鑰留著不註冊；每多註冊一個金鑰版，每次工具呼叫約多讀 1,900 token 的伺服器說明（五個約 9,400，2026-11-01 實測）；「註冊網頁」開官方申請頁，金鑰免費；「測試」對 parallel／exa／tavily 會真的用掉 1 次搜尋額度", wrap=1200, row=0, column=0, columnspan=8, sticky="w", pady=(6, 0))

        # Chrome
        c0 = s["chrome"]
        cf = self._section(f"Claude in Chrome（開網頁看、操作需登入網站、教操作前核對畫面）　共 3 項檢查：✅ {sum(1 for v in (c0['extension'], c0['native_host']) if v is True)} 已通過、1 項要手動按")
        c = s["chrome"]
        ttk.Label(cf, text=f"① 擴充功能已安裝：{MARK[c['extension']]}　② 已和 Claude Code 登記（native host）：{MARK[c['native_host']]}　"
                           f"③ 實際連線：按右邊按鈕測（約一場對話開場的用量，不自動跑）", wraplength=900, justify="left").grid(row=0, column=0, sticky="w")
        cf.columnconfigure(0, weight=1)
        ttk.Button(cf, text="③ 實際連線測試", command=self.do_chrome_test).grid(row=0, column=1, padx=6)
        self.chrome_var = tk.BooleanVar(value=bool(c["default_enabled"]))
        cb = ttk.Checkbutton(cf, text="Enabled by default（每場對話自動連 Chrome；寫 ~/.claude.json，會先備份）", variable=self.chrome_var, command=self.update_diff)
        cb.grid(row=1, column=0, sticky="w")
        if c["default_enabled"] is None:
            cb.state(["disabled"])
            ttk.Label(cf, text="（~/.claude.json 內容讀不懂，不敢寫入：先開一次 Claude Code 再回來）", foreground="#555").grid(row=1, column=1, sticky="w")
        ttk.Label(cf, text="沒裝擴充：Chrome 線上商店搜「Claude in Chrome」，同一帳號登入。", foreground="#555").grid(row=2, column=0, sticky="w")
        if c["native_host"] is False:
            self.notes.append(ttk.Label(cf, text="② 是 ❌ 不用手動處理：官方說明第一次在 Claude Code 啟用 Chrome 時會自動登記。勾上面這格並套用，再開一場 Claude Code 對話（或按 ③）；登記後重開 Chrome 一次。",
                                        foreground="#555", wraplength=900, justify="left"))
            self.notes[-1].grid(row=3, column=0, columnspan=2, sticky="w")

        self.update_diff()
        self._fit_notes()

    # ---------- 表單 ↔ 畫面 ----------
    def _collect(self) -> gm.Form:
        f = gm.form_from_state(self.state)
        f.web_enabled = self.web_var.get()
        f.servers = {n: v.get() for n, v in self.server_vars.items()}
        f.env = {k: v.get().strip() for k, v in self.env_vars.items()}
        f.video_enabled = self.video_var.get()
        f.devtools_enabled = self.devtools_var.get()
        f.usage_guard = self.guard_var.get()
        f.source_guard = self.sguard_var.get()
        f.usage_alert = self.ualert_var.get()
        f.skill_managed = self.skm_var.get()
        label2mode = {v: k for k, v in gm.SKILL_MODE_LABEL.items()}
        f.skill_modes = {n: label2mode.get(v.get(), "on") for n, v in self.sk_vars.items()}
        f.download_dir = self.dl_var.get().strip()
        for n in self.key_vars:
            keys, notes = self._key_pairs(n)
            if keys != self.key_orig.get(n, []):
                f.keys[n] = keys
            if gm.note_list(notes) != gm.note_list(self.note_orig.get(n)):
                f.key_notes[n] = notes
        for n, mv in self.mode_vars.items():
            has_key = bool(self._key_values(n))
            f.key_modes[n] = MODE_VALUE.get(mv.get(), "fallback") if has_key else "fallback"
        # GU-05：數值欄位的檢查全在 gm.valid_*（唯一來源）；不合法就丟 ValueError，由 update_diff 顯示「表單有誤：…」、套用／匯出前跳訊息，
        # 不再無聲退回舊值（原本 0、-5、nan 都寫得進去，亂打字則「將變更」顯示「無」）
        # 審查 RV-02：欄位值與目前狀態相同（沒動過）就沿用原值、不檢查——使用者手改進設定檔的舊值（例如門檻 0.5）不該讓整張表單一直「有誤」
        base = gm.form_from_state(self.state)

        def keep_or(raw, cur, check):
            return cur if gm._unchanged(raw, cur) else check(raw)
        f.thresholds = {k: keep_or(var.get(), base.thresholds.get(k), lambda raw, k=k: gm.valid_threshold(raw, gm.THRESHOLD_LABELS[k]))
                        for k, var in (("fiveHour", self.five_var), ("sevenDay", self.seven_var))}
        f.task_check = {"enabled": self.tc_var.get(),
                        "minutes": keep_or(self.tc_min_var.get(), base.task_check.get("minutes"), lambda raw: gm.valid_task_minutes(raw))}
        f.sub_brief = {k: v.get() for k, v in self.sb_vars.items()}
        f.mem_gb = gm.valid_mem_gb(self.mem_var.get())
        f.project_auto = {k: v.get() for k, v in self.pa_vars.items()}
        for k, v in self.pa_int_vars.items():
            f.project_auto[k] = gm.valid_pa_int(k, v.get())
        if self.state["chrome"]["default_enabled"] is not None:
            f.chrome_default_enabled = self.chrome_var.get()
        return f

    def _safe_collect(self, title: str):
        """按鈕動作用：表單數值不合法就跳訊息並回 None（不讓 ValueError 逃出 Tk callback）。"""
        try:
            return self._collect()
        except ValueError as e:
            messagebox.showerror(title, f"表單有誤，請先改正：{e}")
            return None

    def _key_pairs(self, n) -> tuple[list[str], list[str]]:
        """畫面上的（金鑰清單, 對應的帳號備註）：空的金鑰列與重複的金鑰連同它的備註一起略過，兩邊順序一致。"""
        keys, notes = [], []
        for kv, nv in zip(self.key_vars.get(n, []), self.note_vars.get(n, [])):
            k = kv.get().strip()
            if k and k not in keys:
                keys.append(k)
                notes.append(nv.get().strip())
        return keys, notes

    def _key_values(self, n) -> list[str]:
        """畫面上這個名稱的金鑰清單（去空白、去空值、去重複；規則同 web.key_list）。"""
        return web.key_list([v.get() for v in self.key_vars.get(n, [])])

    @staticmethod
    def _key_status_text(cur: list, orig: list) -> str:
        if cur == orig:
            return (f"已設定 {len(orig)} 把" if len(orig) > 1 else "已設定") if orig else "未設定"
        if not cur:
            return "將清除" if orig else "未設定"
        return f"將更新（{len(cur)} 把）" if len(cur) > 1 else "將更新"

    def _align_keys(self):
        """金鑰區各段的欄位對齊（每列元件寬度固定，建立時對齊一次即可；加減金鑰只改那一段的高度）。"""
        self.root.update_idletasks()
        SectionStack.align_columns(self.key_parts, range(0, 7))

    def _render_key_rows(self, n):
        """重畫某個名稱的金鑰列：每把一列（輸入框、顯示、測試、刪除），最後一顆「＋ 再加一把」。"""
        lf = self.key_frames[n]
        for w in lf.winfo_children():
            w.destroy()
        for j, var in enumerate(self.key_vars[n]):
            ttk.Label(lf, text=f"#{j + 1}", width=3, foreground="#555").grid(row=j, column=0, sticky="w")
            ent = ttk.Entry(lf, textvariable=var, width=26, show="•")
            ent.grid(row=j, column=1, sticky="w", padx=(0, 4))
            if not getattr(var, "_cds_traced", False):
                var.trace_add("write", lambda *a, n=n: self._key_typed(n))
                var._cds_traced = True
            ttk.Button(lf, text="顯示", width=5, command=lambda e=ent: e.configure(show="" if e.cget("show") else "•")).grid(row=j, column=2)
            ttk.Button(lf, text="測試", width=5, command=lambda n=n, j=j: self.do_test_key(n, j)).grid(row=j, column=3, padx=2)
            ttk.Button(lf, text="刪除", width=5, command=lambda n=n, j=j: self._key_remove(n, j)).grid(row=j, column=4)
            nv = self.note_vars[n][j]
            if not getattr(nv, "_cds_traced", False):
                nv.trace_add("write", lambda *a: self.update_diff())
                nv._cds_traced = True
            ttk.Entry(lf, textvariable=nv, width=24).grid(row=j, column=5, sticky="w", padx=(8, 0))
        ttk.Button(lf, text="＋ 再加一把", command=lambda n=n: self._key_add(n)).grid(row=len(self.key_vars[n]), column=1, sticky="w", pady=(2, 0))

    def _key_add(self, n):
        self.key_vars[n].append(tk.StringVar(value=""))
        self.note_vars[n].append(tk.StringVar(value=""))
        self._render_key_rows(n)
        self._key_typed(n)

    def _key_remove(self, n, j):
        if len(self.key_vars[n]) <= 1:
            self.key_vars[n][0].set("")  # 只剩一格：清空，保留輸入框
            self.note_vars[n][0].set("")
        else:
            del self.key_vars[n][j]
            del self.note_vars[n][j]  # 備註跟著那把金鑰一起刪
            self._render_key_rows(n)
        self._key_typed(n)

    def _key_typed(self, n):
        cur = self._key_values(n)
        orig = self.key_orig.get(n, [])
        self.key_dirty[n] = cur != orig
        cb = self.mode_boxes.get(n)
        if cb is not None:  # 有值才能選模式；清空就鎖回免費優先
            if cur:
                cb.state(["!disabled"])
            else:
                self.mode_vars[n].set("免費優先")
                cb.state(["disabled"])
        self.key_status[n].set(self._key_status_text(cur, orig))
        self.update_diff()

    def update_diff(self):
        try:
            ch = gm.diff(self.state, self._collect())
        except Exception as e:  # noqa: BLE001
            self.diff_var.set(f"將變更：（表單有誤：{e}）")
            self.diff_text.configure(state="normal"); self.diff_text.delete("1.0", "end"); self.diff_text.configure(state="disabled", height=1)
            return
        self._set_diff(ch)

    def _set_diff(self, ch):
        self.diff_var.set("將變更：無（按套用不會動任何東西）" if not ch else f"將變更 共 {len(ch)} 項：")
        self.diff_text.configure(state="normal")
        self.diff_text.delete("1.0", "end")
        self.diff_text.insert("end", chr(10).join(f"{i}. {c.text}" for i, c in enumerate(ch, 1)))
        self.diff_text.configure(state="disabled", height=max(1, min(len(ch), 6)))  # 最多 6 行，再多就在框內捲（滾輪）

    def set_preset(self, on: bool):
        cur = self._safe_collect("全部啟用" if on else "全部關閉")
        if cur is None:
            return
        f = gm.preset(cur, self.state, on)
        self.web_var.set(f.web_enabled)
        for n, v in self.server_vars.items():
            v.set(f.servers.get(n, False))
        self.video_var.set(f.video_enabled)
        self.devtools_var.set(f.devtools_enabled)
        self.guard_var.set(f.usage_guard)
        self.sguard_var.set(f.source_guard)
        self.ualert_var.set(f.usage_alert)
        if self.state["chrome"]["default_enabled"] is not None and f.chrome_default_enabled is not None:
            self.chrome_var.set(f.chrome_default_enabled)
        self.update_diff()

    def pick_dir(self):
        d = filedialog.askdirectory(title="下載資料夾")
        if d:
            self.dl_var.set(d)

    # ---------- 背景工作 ----------
    def _log(self, line: str):
        self.q.put(("log", line))

    def _pump(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.log.configure(state="normal")
                    self.log.insert("end", payload + "\n")
                    self.log.see("end")
                    self.log.configure(state="disabled")
                elif kind == "done":
                    self.busy = False
                    self.apply_btn.configure(state="normal")
                    if payload:
                        self.refresh()
                    close = gm.should_close_after_apply(getattr(self, "_close_after_apply", False), getattr(self, "_apply_code", None))
                    self._close_after_apply, self._apply_code = False, None  # GU-06：不論關不關都清掉；套用失敗（有 ❌）不關窗
                    if close:
                        self._finish_close()
                        return
                    if getattr(self, "_relaunch", False):
                        self._relaunch = False
                        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                        # PyInstaller onefile：子程序若繼承父程序的環境，bootloader 會把它當同一個應用的 worker，直接用父程序的 _MEI 暫存資料夾；
                        # 父程序一關就刪掉那個資料夾，新視窗「Can't find a usable init.tcl」（0.11.9 使用者實測）。官方解法：PYINSTALLER_RESET_ENVIRONMENT=1
                        # 讓它重新解壓成獨立的頂層程序（pyinstaller.org/en/stable/common-issues-and-pitfalls.html「Restarting an application as an independent process」）
                        env = {k: v for k, v in os.environ.items() if k not in ("TCL_LIBRARY", "TK_LIBRARY")}
                        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
                        subprocess.Popen(gm.relaunch_command(sys.executable, self.lay.home), cwd=str(Path(sys.executable).parent), close_fds=True, creationflags=flags, env=env)
                        self.root.destroy()
                        return
                    pending = getattr(self, "_pending_update", None)
                    if pending:  # 「檢查更新」結束後才問要不要下載；在 busy 解除前問，按「是」會被「還在執行」擋掉（0.11.5 實測：只印有新版、從不下載）
                        self._pending_update = None
                        self._ask_update(pending)
                elif kind == "state":
                    self.state = payload
                    self.form = gm.form_from_state(self.state)
                    self._rebuild()
                elif kind == "state_error":
                    messagebox.showerror("讀取狀態失敗", payload)
                elif kind == "oldexe":
                    what, name = payload
                    if what == "deleted":
                        self._log(f"✅ 已刪除舊的視窗程式 {name}")
                    elif what == "done":
                        self._log("✅ 舊的視窗程式已全部刪完")
                        if getattr(self, "_close_when_cleaned", False):
                            self.root.destroy()
                            return
                    else:
                        self._old_exe_gave_up = True
                        self._log(f"⚠️ 90 秒內刪不掉 {name}（還被鎖著或沒有權限）；下次開啟會再試，也可以自己刪")
                        if getattr(self, "_close_when_cleaned", False):
                            messagebox.showinfo("刪不掉", f"{name} 90 秒內刪不掉，先關閉視窗；下次開啟會再試，或你自己刪掉它。")
                            self.root.destroy()
                            return
                elif kind == "keystatus":
                    n, text = payload
                    self.key_status[n].set(text)
                elif kind == "usage":
                    self.usage_var.set(payload)
        except queue.Empty:
            pass
        self.root.after(100, self._pump)

    def _busy_msg(self):
        messagebox.showinfo("稍等", f"「{getattr(self, 'busy_what', '上一個工作')}」還在執行，請等它跑完再按（結果會印在下方紀錄；套用、檢查、更新、測試會寫同一份設定檔，所以一次只跑一個）。")

    def _run_bg(self, fn, refresh_after=True, what="上一個工作"):
        if self.busy:
            self._busy_msg()
            return False
        self.busy = True
        self.busy_what = what
        self.apply_btn.configure(state="disabled")

        def work():
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                self._log(f"❌ 例外：{type(e).__name__}: {e}")
            finally:
                self.q.put(("done", refresh_after))
        threading.Thread(target=work, daemon=True).start()
        return True

    # ---------- 動作 ----------
    def refresh(self):
        """讀狀態（偵測環境）在背景跑，視窗先出現；讀完由 _pump 的 "state" 訊息畫內容。期間算 busy，按鈕會說「稍等」。"""
        if self.busy:
            self._busy_msg()
            return
        self.busy = True
        self.busy_what = "讀取狀態（偵測環境）"
        self.apply_btn.configure(state="disabled")
        if not self.state:
            self.title_var.set("claude-dev-system 設定　讀取中…")
        self.sub_var.set(f"設定目錄：{self.lay.home}　偵測環境中（Python、Claude Code、ffmpeg、PowerShell、影片套件）…")

        def work():
            try:
                _ensure_python()
                st = gm.read_state(self.lay, repo=self.repo, python=PY if FROZEN else None, importer=gm.system_importer(PY) if FROZEN else gm.video.default_importer)
                self.q.put(("state", st))
            except Exception as e:  # noqa: BLE001
                self.q.put(("state_error", f"{type(e).__name__}: {e}"))
            finally:
                self.q.put(("done", False))
        threading.Thread(target=work, daemon=True).start()

    def do_apply(self, close_after: bool = False):
        """close_after＝關窗時選了「先套用」：套用成功才關窗（gm.should_close_after_apply）；任何提早 return 都不留旗標（GU-06）。"""
        form = self._safe_collect("套用")
        if form is None:
            return
        ch = gm.diff(self.state, form)
        if not ch:
            messagebox.showinfo("套用", "沒有變更。")
            return
        if not _ensure_python():
            messagebox.showerror("套用", "找不到系統的 Python ≥3.10（hook 與影片工具要用它）。請先在「環境」區按「開下載頁」安裝 Python，裝好後重開本程式。")
            return
        if not close_after and not messagebox.askyesno("套用", "將執行：\n\n" + "\n".join("• " + c.text for c in ch) + "\n\n確定？"):
            return
        state = self.state

        def job():
            self._log("=== 套用開始 ===")
            code = gm.apply_form(self.lay, PY, state, form, self._log, repo=self.repo)
            self._apply_code = code
            self._log(f"=== 套用{'完成' if code == 0 else '完成但有項目失敗（見 ❌）'}；正在跑的 Claude Code 對話也會即時套用（hook、規則、skill、設定都會重新讀） ===")
        self._apply_code = None
        if self._run_bg(job, what="套用"):
            self._close_after_apply = close_after

    def do_verify(self):
        def job():
            self._log("=== verify ===")
            code, lines = commands.verify(self.lay, repo=self.repo, importer=gm.system_importer(PY) if FROZEN else gm.video.default_importer)  # exe 內建的 Python 沒裝 yt-dlp，要問系統 Python
            for ln in lines:
                self._log(web.mask(ln, gm._local(self.lay)))
        self._run_bg(job, refresh_after=False, what="檢查（verify）")

    def do_install(self, action: str):
        gpu = False
        if action == "faster_whisper":
            gpu = messagebox.askyesno("faster-whisper", "這台有 NVIDIA 顯卡嗎？\n是：一併裝 CUDA 套件（約 1.5GB，GPU 辨識快 8 倍）\n否：純 CPU")
        if action in gm.INSTALL_CONFIRM and not messagebox.askyesno(gm.INSTALL_LABELS.get(action, action), gm.INSTALL_CONFIRM[action]):
            return

        def job():
            self._log(f"=== 安裝 {action} ===")
            code, out = gm.install_action(action, _ensure_python(), gpu=gpu)
            self._log(out.strip()[-1200:] or "(無輸出)")
            self._log(f"{'✅' if code == 0 else '❌'} 結束碼 {code}")
            if code == 0:
                self._log("開著的 Claude Code 對話要重開才看得到新裝的程式；這個視窗不用關。")
            if code != 0:
                hint = gm.install_hint(code, out or "")
                if hint:
                    self._log("說明：" + hint)
        self._run_bg(job, what="安裝環境元件")

    def do_test_key(self, n: str, j: int = 0):
        # 框內的值（含尚未套用的）；成對的金鑰（TDX id／secret）取同一序號的那把，沒有就取第一把
        keys = {}
        for m, vs in self.key_vars.items():
            raw = [v.get().strip() for v in vs]
            pick = raw[j] if j < len(raw) and raw[j] else next((x for x in raw if x), "")
            if pick:
                keys[m] = pick
        vs = self.key_vars[n]
        val = vs[j].get().strip() if j < len(vs) else ""
        if not val:
            messagebox.showinfo("測試", "請先輸入金鑰")
            return
        if self.busy:
            self._busy_msg()
            return
        self.q.put(("keystatus", (n, "測試中…")))
        nvs = self.note_vars.get(n, [])
        acct = nvs[j].get().strip() if j < len(nvs) else ""  # GU-09：tk 變數只在主執行緒讀，值傳給工作執行緒

        def job():
            ok, msg = gm.test_key(n, val, keys)
            self.q.put(("keystatus", (n, f"#{j + 1} {'✅ 有效' if ok else '❌ 無效'} {msg}")))
            self._log(f"金鑰 {n} #{j + 1}{'（帳號：' + acct + '）' if acct else '（帳號備註未填）'} 測試：{'✅' if ok else '❌'} {msg}")
        self._run_bg(job, refresh_after=False, what="測試金鑰")

    def _apply_update_now(self, title: str) -> int:
        """把 self.repo 的版本套用到 Claude Code（在背景執行緒跑）；一鍵更新第 2 步與開窗自動修復共用。回 exit code，例外回 1。
        exe 內建的安裝程式碼與 app/ 不同 → 交給 app/ 的新版 install.py update（appdir.update_argv）。"""
        self._log(f"=== {title} ===")
        try:
            argv = appdir.update_argv(REPO, self.repo, PY) if FROZEN else None
            if argv:  # exe 內建的安裝程式碼比 app/ 舊 → 用新版安裝器套用
                self._log("（視窗程式內建的安裝程式較舊，改用剛下載的新版安裝器套用）")
                code = appdir.run_update(argv, self._log)
            else:
                state = gm.read_state(self.lay, repo=self.repo, python=PY if FROZEN else None, importer=gm.system_importer(PY) if FROZEN else gm.video.default_importer)
                code = gm.apply_form(self.lay, PY, state, gm.form_from_state(state), self._log, repo=self.repo)
            self._log(f"=== 套用{'完成' if code == 0 else '完成但有項目失敗（見 ❌）'}；正在跑的 Claude Code 對話也會即時套用（hook、規則、skill、設定都會重新讀） ===")
            return code
        except Exception as e:  # noqa: BLE001
            self._log(f"❌ 套用失敗：{type(e).__name__}: {e}；繼續檢查視窗程式（換成新版 exe 後再按「套用」）")
            return 1

    def _auto_check_update(self, tries: int = 0):
        if self.busy:
            if tries < 20:  # 狀態還在背景讀：每秒再看一次，最多 20 秒
                self.root.after(1000, lambda: self._auto_check_update(tries + 1))
            return
        if not self._stale_checked:  # 0.39.3：上次是舊安裝程式套用的（舊 exe 一鍵更新）→ 先用新程式重新套用一次，再檢查更新
            self._stale_checked = True
            try:
                stale = commands.stale_apply(commands.mf.load(self.lay.manifest))
            except Exception:  # noqa: BLE001  manifest 讀不到／schema 太新：交給一般流程與 verify 處理
                stale = None
            if stale and (not FROZEN or _ensure_python()):
                self._log(f"⚠️ {stale}；自動重新套用…")
                if self._run_bg(lambda: self._apply_update_now("自動重新套用（補上次舊安裝程式沒做到的步驟）"), what="自動重新套用"):
                    self.root.after(1000, lambda: self._auto_check_update(0))
                return

        def job():
            self._check_updates(manual=False)
            rep = sorted((self.lay.home / "state" / "selftest-reports").glob("selftest-*.json")) if (self.lay.home / "state" / "selftest-reports").exists() else []
            if not rep or time.time() - rep[-1].stat().st_mtime > 30 * 86400:
                self._log("提醒：超過 30 天沒跑自我測試（或從沒跑過）；外部服務與 Claude Code 改版會讓規則失效，建議按「自我測試」選快測 3 題（約 10 分鐘）")
        self._run_bg(job, refresh_after=False, what="開窗自動檢查更新")

    def do_check_update(self):
        def job():
            self._log("=== 檢查更新（GitHub main 的 config/VERSION）===")
            self._check_updates(manual=True)
        self._run_bg(job, refresh_after=False, what="檢查更新")

    def _check_updates(self, manual: bool):
        """開窗自動檢查與「檢查更新」按鈕共用的檢查流程（在背景執行緒跑）：查規則版本，沒新版再查 exe，由 appdir.update_plan 判斷有沒有東西要更新。
        GU-10：自動檢查原本只比規則版本、不查 exe，可能顯示「已是最新」但 exe 其實是舊的。自動檢查查 exe 時不跑備援、失敗安靜略過（check_exe_update 的網路呼叫有 20 秒逾時）。"""
        info = appdir.check_update(self.lay, REPO)
        if info["error"]:
            self._log(f"❌ {info['error']}" if manual else f"自動檢查更新：{info['error']}（可稍後按「檢查更新」）")
            # 規則讀不到時仍查 exe（0.32.4）：exe 走 Releases、不看分支；0.32.3 主分支 master 改名 main 後，
            # 舊 exe 讀 raw master 404 就整個停住、連 exe 新版都不查，只能手動下載。換成新 exe 就能自救。
            ex = self._exe_update_info(quiet=not manual)
            if appdir.update_plan(info, ex) == "exe_only":
                self._log(f"但視窗程式有新版：v{ex['tag']}（執行中的是 v{repo_version(REPO)}），換新 exe 後再檢查規則")
                self._pending_update = {**info, "exe_only": True}
            return
        ex = None if info["newer"] else self._exe_update_info(quiet=not manual)  # 規則有新版時更新流程自己會處理 exe，不重複查
        plan = appdir.update_plan(info, ex)
        pre = "" if manual else "自動檢查更新："
        if plan == "rules":
            self._log(f"有新版：v{info['local']} → v{info['remote']}" if manual else f"{pre}有新版 v{info['local']} → v{info['remote']}")
            self._pending_update = info
        elif plan == "exe_only":
            if manual:
                self._log(f"✅ 規則／工具已是最新：v{info['local']}（GitHub v{info['remote']}）")
                self._log(f"但視窗程式有新版：v{ex['tag']}（執行中的是 v{repo_version(REPO)}）")
            else:
                self._log(f"{pre}規則／工具已是最新 v{info['local']}，但視窗程式有新版：v{ex['tag']}（執行中的是 v{repo_version(REPO)}）")
            self._pending_update = {**info, "exe_only": True}
        else:
            self._log(f"✅ 規則／工具已是最新：v{info['local']}（GitHub v{info['remote']}）" if manual else f"{pre}已是最新 v{info['local']}")

    def _exe_update_info(self, quiet: bool = False):
        """exe 模式才查 Release；原始碼模式回 None。自己查失敗就改用 app/ 的新版更新程式查（備援）。
        quiet＝開窗自動檢查：查不到就安靜回 None，不印警告、不跑備援（備援的子程序最長可跑 10 分鐘，不該卡在開窗檢查）。"""
        if not FROZEN:
            return None
        ex = appdir.check_exe_update(repo_version(REPO))
        if ex["error"]:
            if quiet:
                return None
            self._log(f"⚠️ 視窗程式：{ex['error']}")
            fb = self._exe_fallback(check_only=True)
            if fb and not fb.get("error"):
                return {"tag": fb["tag"], "newer": fb["newer"], "fallback": True, "error": None}
            return None
        return ex

    def _exe_fallback(self, check_only: bool = False):
        """備援：用「檢查更新」下載到 app/ 的新版更新程式（selfupdate_exe.py），交給系統 Python 查／換 exe。
        exe 內建的更新程式碼有 bug 時（0.11.14 憑證錯誤那次），靠它不用手動下載新 exe。回結果 dict；沒有 app/ 或系統 Python 回 None。"""
        script = self.repo / "installer" / "selfupdate_exe.py"
        if self.repo == REPO or not script.exists() or not PY:
            return None
        self._log("改用已下載的新版更新程式再試（備援）…")
        try:
            r = subprocess.run([PY, str(script), "--exe", sys.executable, "--current", repo_version(REPO)] + (["--check-only"] if check_only else []),
                               capture_output=True, timeout=600)
            lines = (r.stdout or b"").decode("utf-8", "replace").strip().splitlines()
            res = json.loads(lines[-1]) if lines else {"error": (r.stderr or b"").decode("utf-8", "replace")[-300:] or "沒有輸出"}
        except Exception as e:  # noqa: BLE001
            res = {"error": f"{type(e).__name__}: {e}"}
        if res.get("error"):
            self._log(f"❌ 備援也失敗：{res['error']}")
        return res

    def _ask_update(self, info):
        exe_only = bool(info.get("exe_only"))
        if exe_only:
            msg = "規則／工具已是最新，但視窗程式（這個 exe）有新版。\n\n按「是」會自動下載、換掉這個 exe 並重開視窗。要現在換嗎？"
        else:
            msg = (f"GitHub 有新版 v{info['remote']}（目前 v{info['local']}）。\n\n按「是」會自動完成全部更新："
                   "下載規則／工具 → 套用到 Claude Code → 視窗程式（exe）有新版就換掉並重開視窗。要現在更新嗎？")
        if not messagebox.askyesno("更新", msg):
            self._log("已略過更新（之後可再按「檢查更新」）")
            return
        if not exe_only and not _ensure_python():
            self._log("❌ 找不到系統的 Python ≥3.10，無法套用。請先在「環境」區安裝 Python，再按「檢查更新」")
            return

        def job():
            if not exe_only:
                # 1) 規則／工具
                try:
                    appdir.download_update(self.lay, self._log)
                except Exception as e:  # noqa: BLE001
                    self._log(f"❌ 下載失敗：{type(e).__name__}: {e}")
                    return
                self.repo = appdir.effective_repo(self.lay)
                # 2) 套用到 Claude Code（只做「更新」這一項，使用者的勾選不變）
                # 失敗也要往下走到第 3 步換 exe，否則舊 exe 會永遠卡在同一個錯誤
                self._apply_update_now("套用新版到 Claude Code")
            # 3) exe 本身
            if not FROZEN:
                self._log("原始碼模式：視窗程式隨 git pull 更新，不用換 exe")
                return
            ex = self._exe_update_info()
            if not ex:
                return
            if ex.get("fallback") and ex["newer"]:  # 自己查不到、備援查得到 → 直接用備援換
                res = self._exe_fallback()
                if res and res.get("swapped"):
                    self._log(f"✅ 視窗程式已換成 v{res['tag']}（備援），正在重開視窗…")
                    self._relaunch = True
                return
            if not ex["newer"]:
                if not exe_only and appdir.code_changed_since(REPO, self.repo):
                    self._log(f"⚠️ 新版改了視窗程式，但 GitHub 的 exe（v{ex['tag']}）還沒建好（通常幾分鐘）；之後再按「檢查更新」會自動換")
                else:
                    self._log(f"視窗程式已是最新（v{ex['tag']}）")
                return
            try:
                exe = Path(sys.executable)
                new = appdir.download_exe(ex, exe, self._log)
                appdir.swap_exe(exe, new)
            except Exception as e:  # noqa: BLE001
                self._log(f"⚠️ 換視窗程式失敗：{type(e).__name__}: {e}")
                res = self._exe_fallback()
                if res and res.get("swapped"):
                    self._log(f"✅ 視窗程式已換成 v{res['tag']}（備援），正在重開視窗…")
                    self._relaunch = True
                else:
                    self._log("❌ 這個 exe 仍可用，但沒換成新版；可到 Releases 手動下載：" + appdir.RELEASES_URL)
                return
            self._log(f"✅ 視窗程式已換成 v{ex['tag']}，正在重開視窗…")
            self._relaunch = True
        self._run_bg(job, what="更新")

    def do_usage(self):
        def job():
            u = gm.refresh_usage(self.lay, PY)
            self.q.put(("usage", u["text"]))
            self._log(u["text"])
        self._run_bg(job, refresh_after=False, what="重新讀取用量")

    def do_selftest(self):
        msg = ("會用全新的無頭 Claude Code 對話重跑 11 道題（停車場 TDX、PowerShell 編碼、影片逐字稿、即時數值 API、"
               "程式庫文件、影片數據與截圖、國外空品、影片動作 Gemini、Chrome 開頁、新專案自動立規矩、有交接紀錄時仍立規矩），比對它實際用了哪些工具。"
               + chr(10) * 2 + "通常 20～40 分鐘（每題上限 9 分鐘，最壞約 80 分鐘）、用掉約 11 場短對話的用量；Chrome 題需要瀏覽器開著。"
               + chr(10) + "注意：測試中 Claude 會自己執行指令、寫檔、讀網頁，沒有人逐步確認；它只在一個空的暫存資料夾工作，但讀到的網頁內容是不受信任的。結果會逐題印在下方紀錄。繼續？")
        ans = messagebox.askyesnocancel("自我測試", msg + chr(10) * 2 + "是＝只跑快測 3 題（PowerShell 編碼、即時數值 API、影片逐字稿，約 10 分鐘）　否＝全部 11 題　取消＝不跑")
        if ans is None:
            return
        smoke = bool(ans)

        def job():
            self._log(f"=== 自我測試開始（claude -p × {3 if smoke else 11}）===")
            code = selftest.run(log=self._log, report_dir=self.lay.home / "state" / "selftest-reports", smoke=smoke)
            self._log(f"=== 自我測試{'全部通過' if code == 0 else '有題目未通過（見 ❌）'} ===")
        self._run_bg(job, refresh_after=False, what="自我測試")

    def do_chrome_test(self):
        if not messagebox.askyesno("Chrome 實際連線測試", "會在背景跑一次 Claude Code（--chrome），約 40 秒，並用掉約一場對話開場的用量。繼續？"):
            return

        def job():
            self._log("=== Chrome 實際連線測試（claude -p --chrome）===")
            ok, msg = gm.chrome_live_test()
            self._log(f"{'✅ 可用' if ok else '❌ 不可用'}：{msg}")
        self._run_bg(job, refresh_after=False, what="Chrome 實際連線測試")

    def do_export(self):
        inc = messagebox.askyesnocancel("匯出設定", "要把金鑰一起匯出嗎？\n\n是＝含金鑰明文（方便搬到新裝置，檔案要妥善保管、不可分享）\n否＝只匯出開關與數值\n取消＝不匯出\n\n（環境安裝如 ffmpeg、PowerShell 7 不在設定檔內，新裝置開視窗後按安裝鈕）")
        if inc is None:
            return
        p = filedialog.asksaveasfilename(title="匯出設定" + ("（含金鑰）" if inc else "（不含金鑰）"), defaultextension=".json",
                                         initialfile="claude-dev-system-profile" + ("-with-keys" if inc else "") + ".json")
        if not p:
            return
        cur = gm._local(self.lay).get("keys") or {}
        form = self._safe_collect("匯出設定")
        if form is None:
            return
        Path(p).write_text(json.dumps(gm.export_profile(self.state, form, include_keys=bool(inc), current_keys=cur), ensure_ascii=False, indent=2), encoding="utf-8")
        self._log(f"已匯出 {p}" + ("（含金鑰明文，請妥善保管）" if inc else "（不含金鑰）"))

    def do_import(self):
        p = filedialog.askopenfilename(title="匯入設定", filetypes=[("JSON", "*.json")])
        if not p:
            return
        cur = self._safe_collect("匯入設定")
        if cur is None:
            return
        try:
            f = gm.import_profile(cur, json.loads(Path(p).read_text(encoding="utf-8")))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("匯入失敗", str(e))
            return
        self.web_var.set(f.web_enabled)
        for n, v in self.server_vars.items():
            v.set(f.servers.get(n, v.get()))
        for k, v in self.env_vars.items():
            v.set(f.env.get(k, v.get()))
        self.video_var.set(f.video_enabled)
        self.devtools_var.set(f.devtools_enabled)
        self.guard_var.set(f.usage_guard)
        self.sguard_var.set(f.source_guard)
        self.ualert_var.set(f.usage_alert)
        self.skm_var.set(f.skill_managed)
        for n, v in self.sk_vars.items():
            if n in f.skill_modes:
                v.set(gm.SKILL_MODE_LABEL.get(f.skill_modes[n], v.get()))
        self.tc_var.set(bool(f.task_check.get("enabled")))
        self.tc_min_var.set(str(int(f.task_check.get("minutes", gm.DEFAULT_TASK_CHECK["minutes"]))))
        for k, v in self.sb_vars.items():
            v.set(bool(f.sub_brief.get(k, v.get())))
        self.mem_var.set(f"{float(f.mem_gb):g}")
        for k, v in self.pa_vars.items():
            v.set(bool(f.project_auto.get(k, v.get())))
        for k, v in self.pa_int_vars.items():
            v.set(str(int(f.project_auto.get(k, v.get()))))
        self.dl_var.set(f.download_dir or "")
        self.five_var.set(str(f.thresholds.get("fiveHour", self.five_var.get())))
        self.seven_var.set(str(f.thresholds.get("sevenDay", self.seven_var.get())))
        for n, mv in self.mode_vars.items():
            mv.set(MODE_LABEL.get(f.key_modes.get(n), "免費優先"))
        if f.chrome_default_enabled is not None and self.state["chrome"]["default_enabled"] is not None:
            self.chrome_var.set(f.chrome_default_enabled)
        n_keys = 0
        for n, v in f.keys.items():
            vals = web.key_list(v)
            if vals and n in self.key_vars:
                self.key_vars[n] = [tk.StringVar(value=x) for x in vals]
                nl = gm.note_list(f.key_notes.get(n)) if f.key_notes.get(n) is not None else [x.get() for x in self.note_vars[n]]
                self.note_vars[n] = [tk.StringVar(value=nl[j] if j < len(nl) else "") for j in range(len(vals))]
                self._render_key_rows(n)
                self._key_typed(n)
                n_keys += len(vals)
        for n, v in f.key_notes.items():
            if v is not None and n in self.note_vars:
                nl = gm.note_list(v)
                for j, nv in enumerate(self.note_vars[n]):
                    nv.set(nl[j] if j < len(nl) else "")
        self._log(f"已匯入 {p}" + (f"（含 {n_keys} 把金鑰，按套用才寫入）" if n_keys else "（不含金鑰）"))
        self.update_diff()

    def do_whats_new(self):
        """功能總覽視窗：讀來源的 docs/whats-new.md，顯示「版本／類型／內容」三欄表（新到舊）。內容欄依視窗寬度自動換行。"""
        if getattr(self, "_wn_win", None) is not None and self._wn_win.winfo_exists():
            self._wn_win.deiconify(); self._wn_win.lift(); self._wn_win.focus_force()
            return
        title, rows = gm.read_whats_new(self.repo)
        if not rows:
            messagebox.showinfo("功能總覽", f"找不到 {Path(self.repo) / gm.WHATS_NEW}")
            return
        w = tk.Toplevel(self.root)
        self._wn_win = w
        w.title("功能總覽")
        w.configure(bg=BG)
        w.geometry("1100x700")
        w.minsize(700, 400)
        head = ttk.Frame(w, padding=(14, 12, 14, 6), style="Page.TFrame")
        head.pack(fill="x")
        ttk.Label(head, text=title or "功能總覽", font=(base_font_name(), 13, "bold"), foreground="#1e3a8a", style="Page.TLabel").pack(side="left")
        installed = self.state.get("version") if self.state.get("installed") else None
        ttk.Label(head, text=f"　已安裝：{('v' + installed) if installed else '尚未安裝'}　（每一版完整細節在 CHANGELOG.md）",
                  foreground=MUTED, style="Page.TLabel").pack(side="left")

        body = ttk.Frame(w, style="Page.TFrame")
        body.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        cv = tk.Canvas(body, highlightthickness=1, highlightbackground=BORDER, bg=CARD, yscrollincrement=1)
        sb = ttk.Scrollbar(body, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        grid = tk.Frame(cv, bg=CARD)
        win = cv.create_window((0, 0), window=grid, anchor="nw")
        font, bold = (base_font_name(), 10), (base_font_name(), 10, "bold")
        widths = (150, 120)  # 版本、類型兩欄固定寬，其餘給內容
        content: list = []
        for c, name in enumerate(("版本", "類型", "內容")):
            tk.Label(grid, text=name, font=bold, bg="#e8eef8", fg="#1e3a8a", anchor="w", padx=10, pady=7).grid(row=0, column=c, sticky="nsew")
        for r, (ver, kind, text) in enumerate(rows, start=1):
            bg = CARD if r % 2 else "#f6f8fb"
            tk.Label(grid, text=ver, font=bold, bg=bg, fg=FG, anchor="nw", justify="left", padx=10, pady=7).grid(row=r, column=0, sticky="nsew")
            tk.Label(grid, text=kind, font=font, bg=bg, fg=ACCENT_DARK, anchor="nw", justify="left", padx=10, pady=7).grid(row=r, column=1, sticky="nsew")
            # Tk 只在空白處斷行：中文夾英文的空白會讓後面整串中文被擠到下一行，改不斷行空白讓它照字元換行
            lab = tk.Label(grid, text=text.replace(" ", " "), font=font, bg=bg, fg=FG, anchor="nw", justify="left", padx=10, pady=7)
            lab.grid(row=r, column=2, sticky="nsew")
            content.append(lab)
        grid.grid_columnconfigure(0, minsize=widths[0])
        grid.grid_columnconfigure(1, minsize=widths[1])
        grid.grid_columnconfigure(2, weight=1)
        # 版本、類型兩欄的實際寬度要量：螢幕縮放 150% 時「類型」欄要 164px，寫死 120 會讓內容欄每行右邊被截掉
        cells = grid.winfo_children()
        side = [max([widths[c]] + [x.winfo_reqwidth() for x in cells if int(x.grid_info()["column"]) == c]) for c in (0, 1)]
        extra = 2 * sum(int(str(content[0].cget(k))) for k in ("padx", "borderwidth", "highlightthickness"))

        def resize(e):
            cv.itemconfigure(win, width=e.width)
            wrap = gm.whats_new_wrap(e.width, side, extra)
            for lab in content:
                lab.configure(wraplength=wrap)
        cv.bind("<Configure>", resize)
        grid.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))

        smooth = SmoothScroll(cv)

        def wheel(e):
            smooth.wheel(e.delta)
            return "break"
        w.bind("<MouseWheel>", wheel)  # 主視窗的滾輪綁在 root 上，這裡在次視窗自己處理，不會捲到後面的設定頁

    def do_backups(self):
        items = gm.list_backups(self.lay)
        if not items:
            messagebox.showinfo("備份", "沒有 settings.json 備份")
            return
        w = tk.Toplevel(self.root)
        w.title("settings.json 備份")
        lb = tk.Listbox(w, width=90, height=12)
        lb.pack(padx=8, pady=8)
        for at, p in items:
            lb.insert("end", f"{at}　{p}")

        def restore():
            i = lb.curselection()
            if not i:
                return
            at, p = items[i[0]]
            if self.busy:
                self._busy_msg()
                return
            if messagebox.askyesno("還原", f"用 {at} 的備份覆蓋現在的 settings.json？（現在的會先另存一份 -before-restore 備份）"):
                gm.restore_backup(self.lay, p)
                self._log(f"已還原 settings.json ← {p}")
                w.destroy()
                self.refresh()
        ttk.Button(w, text="還原選取的備份", command=restore).pack(pady=4)

    def do_uninstall(self):
        if not messagebox.askyesno("解除安裝", "只移除這套工具加進去的東西：\n• settings.json 裡本工具的 hook 條目與 env\n• CLAUDE.md 的標記區塊\n• 它註冊的 MCP\n• 規則／工具檔與本工具的 skill\n\n"
                                            "不會移除：pip 裝的 yt-dlp／faster-whisper、ffmpeg、PowerShell 7、Chrome 擴充、Python、Claude Code、金鑰檔 local.json、state/usage.json、這個設定程式本身。會順便刪 state/selftest-reports。\n\n確定？"):
            return

        def job():
            self._log("=== 解除安裝 ===")
            code, lines = commands.uninstall(self.lay)
            for ln in lines:
                self._log(web.mask(ln, gm._local(self.lay)))
            if code != 0:  # 0.27.0 起 MCP 移除失敗會回 1、安裝紀錄留著：要讓使用者知道沒有完全移除、可以再按一次
                self._log(f"❌ 解除安裝沒有完全成功（結束碼 {code}）：上面標 ❌ 的項目處理好之後再按一次「解除安裝」，會接著移除剩下的")
        self._run_bg(job, what="解除安裝")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="claude-dev-system 設定視窗")
    ap.add_argument("--claude-home")
    ap.add_argument("--selfcheck", metavar="輸出檔", help="不開視窗：把狀態寫成 JSON 到指定檔後結束（執行檔冒煙測試用）")
    ap.add_argument("--after-update", action="store_true", help="（內部用）視窗內換完 exe 後重開時帶的旗標")
    a = ap.parse_args(argv)
    if a.selfcheck:
        try:
            lay = Layout(claude_home(a.claude_home))
            repo = appdir.effective_repo(lay)
            s = gm.read_state(lay, repo=repo, python=PY if FROZEN else None, importer=gm.system_importer(PY) if FROZEN else gm.video.default_importer)
            out = {"frozen": FROZEN, "repo": str(repo), "repo_version": s["repo_version"], "installed": s["installed"], "version": s["version"],
                   "python": PY, "env": {k: [v.ok, v.detail] for k, v in s["env"].items()}, "keys_present": sum(1 for k in s["keys"].values() if k["present"]),
                   "servers": list(s["web"]["servers"])}
            Path(a.selfcheck).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            return 0
        except Exception:  # noqa: BLE001  視窗模式沒有主控台，錯誤要寫進檔案才看得到（CI 用）
            import traceback
            Path(a.selfcheck).write_text(json.dumps({"error": traceback.format_exc()}, ensure_ascii=False, indent=1), encoding="utf-8")
            return 1
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", max(1.0, root.winfo_fpixels("1i") / 72.0))
    except Exception:  # noqa: BLE001
        pass
    app = App(root, Layout(claude_home(a.claude_home)))
    if a.after_update:
        app._log(f"✅ 視窗程式已更新為 v{repo_version(REPO)}")
    if FROZEN:
        app.start_old_exe_cleanup()  # 0.11.12 實測：開窗時只試 3 秒刪不掉；0.11.14 起背景重試並把進度印在紀錄，關閉時沒刪完會問
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
