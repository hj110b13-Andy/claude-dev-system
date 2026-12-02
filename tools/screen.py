#!/usr/bin/env python3
"""看使用者的電腦畫面並像使用者一樣操作：截圖、滑鼠、鍵盤、開程式。只用標準庫。

起因（2026-12-02 B140_TCPERR_Project）：要教使用者操作 Windows 防火牆進階設定（wf.msc）與 GalilTools，
規則要求「先看到畫面才寫步驟」，但桌面軟體只能請使用者截圖貼上。使用者：「你載一下工具，……之後任何電腦都能使用」，
接著：「也順便加入可操作整個桌面的工具好了，包括整台電腦能跟使用者一樣的操作，也能軟體並看到與控制軟體等等」。

用法（Windows 用 py -3；shot 最後一行是 PNG 路徑，接著用 Read 看）：
  python screen.py list                        # 列出可見視窗（代碼、程序、大小、標題）
  python screen.py shot                        # 整個桌面（多螢幕全部）
  python screen.py shot --window 防火牆        # 標題含「防火牆」或程序名稱是它的視窗（取最前面那個）
  python screen.py shot --window GalilTools --front   # 先還原並拉到最前面再截
  python screen.py click 512 300 --shot        # 點「上一張截圖」上 (512,300) 的位置，做完再截一張確認
  python screen.py click 512 300 --double / --button right / --screen（x,y 直接是螢幕座標）
  python screen.py type "MG _XQ0" --shot       # 在目前前景視窗打字（預設剪貼簿貼上，不受注音輸入法影響）
  python screen.py key enter                   # 按鍵；組合鍵 ctrl+s、alt+f4；可多個依序 key tab tab enter
  python screen.py scroll 3 --at 400,300       # 滾輪往下 3 格（負數往上）
  python screen.py focus GalilTools            # 切到該視窗
  python screen.py open wf.msc                 # 開檔案／資料夾／網址／程式；帶參數：open notepad.exe a.txt

座標：click／move／scroll 的 x,y 預設是「上一張截圖」上量到的像素，自動依當時的視窗位置與縮放換算成螢幕座標
（紀錄在暫存資料夾 cds-screen/last.json）。所以一定是先 shot、看圖、再點；視窗移動過就重截。

限制（可判定）：
- 截圖從螢幕 DC 複製（BitBlt／StretchBlt＋HALFTONE 縮圖，自己寫 PNG），截視窗是截螢幕上那個範圍：被蓋住的部分會截到
  上面的視窗，要完整就 --front。以系統管理員執行的視窗（如 mmc 開的 wf.msc）截得到，但一般權限的程式「還原、切前景、
  點擊、打字」都會被 Windows 擋（UIPI；SendInput 不回報失敗），所以 click／type／key／focus 先查目標視窗權限，
  是系統管理員視窗就回 3、請使用者自己操作或改用指令（2026-12-02 wf.msc 實測還原不了）。
- UAC 確認視窗在安全桌面上，截不到也點不到。鎖定畫面時截圖失敗。
- macOS 只支援 shot（整個螢幕，呼叫內建 screencapture）與 open；其他系統未支援。
- 預設寬度上限 1600（看得清字又不浪費 token）。
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import zlib


def png_bytes(width: int, height: int, rgb: bytes) -> bytes:
    """rgb：由上到下、每列 width*3 位元組。"""
    stride = width * 3
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter：None
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))


def bgra_to_rgb(bgra: bytes) -> bytes:
    n = len(bgra) // 4
    out = bytearray(n * 3)
    out[0::3] = bgra[2::4]
    out[1::3] = bgra[1::4]
    out[2::3] = bgra[0::4]
    return bytes(out)


def fit(w: int, h: int, max_width: int) -> tuple[int, int]:
    if max_width and w > max_width:
        return max_width, max(1, round(h * max_width / w))
    return w, h


# ---------------- Windows ----------------
def _win():
    import ctypes
    from ctypes import wintypes as wt
    u32, g32, k32 = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.kernel32
    try:  # 拿真實像素座標（高 DPI 螢幕不被縮放）
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            u32.SetProcessDPIAware()
        except Exception:
            pass
    u32.GetWindowTextLengthW.argtypes = [wt.HWND]
    u32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    u32.IsWindowVisible.argtypes = [wt.HWND]
    u32.IsIconic.argtypes = [wt.HWND]
    u32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    u32.SetForegroundWindow.argtypes = [wt.HWND]
    u32.GetDC.argtypes = [wt.HWND]
    u32.GetDC.restype = wt.HDC
    u32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    g32.CreateCompatibleDC.argtypes = [wt.HDC]
    g32.CreateCompatibleDC.restype = wt.HDC
    g32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
    g32.CreateCompatibleBitmap.restype = wt.HBITMAP
    g32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    g32.SelectObject.restype = wt.HGDIOBJ
    g32.SetStretchBltMode.argtypes = [wt.HDC, ctypes.c_int]
    g32.StretchBlt.argtypes = [wt.HDC] + [ctypes.c_int] * 4 + [wt.HDC] + [ctypes.c_int] * 4 + [wt.DWORD]
    g32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]
    g32.DeleteObject.argtypes = [wt.HGDIOBJ]
    g32.DeleteDC.argtypes = [wt.HDC]
    k32.OpenProcess.restype = wt.HANDLE
    k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    return ctypes, wt, u32, g32, k32


def win_list() -> list[dict]:
    ctypes, wt, u32, _, k32 = _win()
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        n = u32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(hwnd, buf, n + 1)
        r = wt.RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        iconic = bool(u32.IsIconic(hwnd))
        if not iconic and (r.right - r.left < 50 or r.bottom - r.top < 50):
            return True
        pid = wt.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        h = k32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            pb = ctypes.create_unicode_buffer(520)
            sz = wt.DWORD(520)
            if k32.QueryFullProcessImageNameW(h, 0, pb, ctypes.byref(sz)):
                exe = os.path.basename(pb.value)
            k32.CloseHandle(h)
        found.append({"hwnd": int(hwnd or 0), "title": buf.value, "exe": exe, "pid": pid.value, "minimized": iconic,
                      "rect": (r.left, r.top, r.right, r.bottom)})
        return True

    u32.EnumWindows(cb, 0)  # 由最上層往下，所以第一個符合的就是最前面的
    return found


def win_capture(rect: tuple[int, int, int, int], max_width: int) -> tuple[int, int, bytes]:
    ctypes, wt, u32, g32, _ = _win()
    x, y, r, b = rect
    w, h = r - x, b - y
    ow, oh = fit(w, h, max_width)
    sdc = u32.GetDC(None)
    mdc = g32.CreateCompatibleDC(sdc)
    bmp = g32.CreateCompatibleBitmap(sdc, ow, oh)
    old = g32.SelectObject(mdc, bmp)
    try:
        g32.SetStretchBltMode(mdc, 4)  # HALFTONE：縮小時字比較清楚
        if not g32.StretchBlt(mdc, 0, 0, ow, oh, sdc, x, y, w, h, 0x00CC0020 | 0x40000000):  # SRCCOPY | CAPTUREBLT
            raise OSError("StretchBlt 失敗（可能是鎖定畫面或安全桌面）")

        class BIH(ctypes.Structure):
            _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                        ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                        ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                        ("biClrImportant", wt.DWORD)]

        bi = BIH(ctypes.sizeof(BIH), ow, -oh, 1, 32, 0, 0, 0, 0, 0, 0)  # 高度負值＝由上到下
        buf = ctypes.create_string_buffer(ow * oh * 4)
        if not g32.GetDIBits(mdc, bmp, 0, oh, buf, ctypes.byref(bi), 0):
            raise OSError("GetDIBits 失敗")
        return ow, oh, bgra_to_rgb(buf.raw)
    finally:
        g32.SelectObject(mdc, old)
        g32.DeleteObject(bmp)
        g32.DeleteDC(mdc)
        u32.ReleaseDC(None, sdc)


def win_desktop_rect() -> tuple[int, int, int, int]:
    _, _, u32, _, _ = _win()
    x, y = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)  # SM_XVIRTUALSCREEN / SM_YVIRTUALSCREEN
    return x, y, x + u32.GetSystemMetrics(78), y + u32.GetSystemMetrics(79)


def pick(windows: list[dict], query: str) -> dict | None:
    q = query.lower()
    for w in windows:
        if q in w["title"].lower() or q == w["exe"].lower() or q + ".exe" == w["exe"].lower():
            return w
    return None


# ---------------- 指令 ----------------
def cmd_list(_a) -> int:
    if sys.platform != "win32":
        print("list 只支援 Windows")
        return 2
    for w in win_list():
        l, t, r, b = w["rect"]
        state = "最小化" if w["minimized"] else f"{r - l}x{b - t}"
        print(f"{w['hwnd']:>10}  {w['exe'][:24]:<24} {state:<10} {w['title']}")
    return 0


def default_out() -> str:
    d = os.path.join(tempfile.gettempdir(), "cds-screen")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, time.strftime("shot_%Y%m%d_%H%M%S.png"))


def cmd_shot(a) -> int:
    out = a.out or default_out()
    if sys.platform == "darwin":
        if a.window:
            print("macOS 版只支援整個螢幕（不加 --window）")
            return 2
        r = subprocess.run(["screencapture", "-x", out])
        if r.returncode != 0:
            print("screencapture 失敗（系統設定 → 隱私權 → 螢幕錄製 要允許終端機）")
            return 1
        print(out)
        return 0
    if sys.platform != "win32":
        print("這個系統還沒支援，請使用者自己截圖")
        return 2
    if a.window:
        w = pick(win_list(), a.window)
        if not w:
            print(f"找不到標題含「{a.window}」的視窗；先跑 list 看標題")
            return 1
        if a.front or w["minimized"]:
            if w["minimized"] and not a.front:
                print("視窗是最小化的，要加 --front 才截得到")
                return 1
            win_focus(w["hwnd"])
            w = pick(win_list(), a.window) or w
            if w["minimized"]:  # 以系統管理員執行的視窗：一般權限的程式還原不了（UIPI，2026-12-02 wf.msc 實測）
                print("視窗還是最小化（可能是以系統管理員執行的視窗，Windows 不允許一般權限的程式還原它）"
                      "→ 請使用者點工作列把它打開，再不加 --front 重截")
                return 3
        rect = w["rect"]
        print(f"視窗：{w['title']}（{w['exe']}）")
    else:
        rect = win_desktop_rect()
    ow, oh, rgb = win_capture(rect, a.max_width)
    with open(out, "wb") as f:
        f.write(png_bytes(ow, oh, rgb))
    save_last({"origin": [rect[0], rect[1]], "scale": (rect[2] - rect[0]) / ow, "size": [ow, oh],
               "window": a.window, "maxWidth": a.max_width, "path": out})
    print(f"{ow}x{oh}")
    print(out)
    return 0


# ---------------- 操作（滑鼠、鍵盤、開程式）----------------
def last_path() -> str:
    d = os.path.join(tempfile.gettempdir(), "cds-screen")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "last.json")


def save_last(info: dict) -> None:
    with open(last_path(), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False)


def load_last() -> dict | None:
    try:
        with open(last_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def to_screen(x: float, y: float, raw: bool, last: dict | None) -> tuple[int, int]:
    """預設 x,y 是「上一張截圖」上的像素位置（Read 看圖量到的），換算成螢幕座標；raw＝已經是螢幕座標。"""
    if raw:
        return int(x), int(y)
    if not last:
        raise SystemExit("還沒有截圖紀錄：先 shot 再點，或加 --screen 直接用螢幕座標")
    s = last["scale"]
    return int(round(last["origin"][0] + x * s)), int(round(last["origin"][1] + y * s))


VK = {"enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
      "insert": 0x2D, "space": 0x20, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24,
      "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12,
      "win": 0x5B, "apps": 0x5D, "printscreen": 0x2C, **{f"f{i}": 0x6F + i for i in range(1, 13)}}
EXTENDED = {0x26, 0x28, 0x25, 0x27, 0x24, 0x23, 0x21, 0x22, 0x2E, 0x2D, 0x5B, 0x5D}


def vk_of(name: str) -> int:
    n = name.strip().lower()
    if n in VK:
        return VK[n]
    if len(n) == 1 and (n.isalnum()):
        return ord(n.upper())
    raise SystemExit(f"不認得的按鍵：{name}（可用 {', '.join(sorted(VK))}、單一英數字）")


def _inp():
    ctypes, wt, u32, _, _ = _win()

    class MI(ctypes.Structure):
        _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                    ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class KI(ctypes.Structure):
        _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t)]

    class HI(ctypes.Structure):
        _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]

    class U(ctypes.Union):
        _fields_ = [("mi", MI), ("ki", KI), ("hi", HI)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wt.DWORD), ("u", U)]

    u32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]

    def send(items):
        arr = (INPUT * len(items))(*items)
        return u32.SendInput(len(items), arr, ctypes.sizeof(INPUT))

    def mouse(flags, data=0):
        return INPUT(type=0, mi=MI(0, 0, ctypes.c_uint32(data).value, flags, 0, 0))

    def key(vk=0, scan=0, flags=0):
        if vk in EXTENDED:
            flags |= 0x0001
        return INPUT(type=1, ki=KI(vk, scan, flags, 0, 0))

    return ctypes, wt, u32, send, mouse, key


def win_focus(hwnd: int) -> None:
    """切前景：暫時把自己的輸入佇列接到目前前景視窗，Windows 才允許換前景（不按任何鍵）。
    2026-12-02 實測：原本「先按一下 Alt」在記事本會打開功能表，下一個打的字被吃掉。"""
    ctypes, wt, u32, _, k32 = _win()
    u32.GetForegroundWindow.restype = wt.HWND
    u32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
    u32.BringWindowToTop.argtypes = [wt.HWND]
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)  # SW_RESTORE
    me = k32.GetCurrentThreadId()
    fg = u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), None)
    attached = fg and fg != me and u32.AttachThreadInput(me, fg, True)
    try:
        u32.BringWindowToTop(hwnd)
        u32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            u32.AttachThreadInput(me, fg, False)
    time.sleep(0.6)


def clipboard(text: str | None = None) -> str | None:
    """text 為 None：讀出目前剪貼簿文字；否則寫入 text。只處理文字（CF_UNICODETEXT）。"""
    ctypes, wt, u32, _, k32 = _win()
    u32.OpenClipboard.argtypes = [wt.HWND]
    u32.GetClipboardData.restype = wt.HANDLE
    u32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
    u32.SetClipboardData.restype = wt.HANDLE
    k32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
    k32.GlobalAlloc.restype = wt.HGLOBAL
    k32.GlobalLock.argtypes = [wt.HGLOBAL]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [wt.HGLOBAL]
    for _ in range(20):  # 別的程式正開著剪貼簿時稍等
        if u32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise OSError("剪貼簿被別的程式占用")
    try:
        if text is None:
            h = u32.GetClipboardData(13)
            if not h:
                return None
            ptr = k32.GlobalLock(h)
            try:
                return ctypes.wstring_at(ptr)
            finally:
                k32.GlobalUnlock(h)
        data = text.encode("utf-16-le") + b"\0\0"
        h = k32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        ptr = k32.GlobalLock(h)
        ctypes.memmove(ptr, data, len(data))
        k32.GlobalUnlock(h)
        u32.EmptyClipboard()
        u32.SetClipboardData(13, h)
        return None
    finally:
        u32.CloseClipboard()


def window_at(x: int, y: int) -> dict:
    ctypes, wt, u32, _, k32 = _win()
    u32.WindowFromPoint.argtypes = [wt.POINT]
    u32.WindowFromPoint.restype = wt.HWND
    u32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
    u32.GetAncestor.restype = wt.HWND
    h = u32.GetAncestor(u32.WindowFromPoint(wt.POINT(x, y)), 2)  # GA_ROOT
    pid = wt.DWORD()
    u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    n = u32.GetWindowTextLengthW(h)
    buf = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(h, buf, n + 1)
    return {"hwnd": int(h or 0), "pid": pid.value, "title": buf.value}


def elevated(pid: int) -> bool | None:
    """True＝以系統管理員執行；None＝查不到（一般權限查系統管理員程序的權杖常被拒，視同 True 處理）。"""
    ctypes, wt, _, _, k32 = _win()
    adv = ctypes.windll.advapi32
    adv.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
    adv.GetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    try:
        tok = wt.HANDLE()
        if not adv.OpenProcessToken(h, 0x0008, ctypes.byref(tok)):
            return None
        try:
            val, n = wt.DWORD(), wt.DWORD()
            if not adv.GetTokenInformation(tok, 20, ctypes.byref(val), 4, ctypes.byref(n)):  # TokenElevation
                return None
            return bool(val.value)
        finally:
            k32.CloseHandle(tok)
    finally:
        k32.CloseHandle(h)


def self_admin() -> bool:
    import ctypes
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def guard_target(w: dict) -> int:
    """目標是系統管理員視窗、自己不是 → 送出的滑鼠鍵盤會被 Windows 靜默丟掉（UIPI，SendInput 不回報），直接停。"""
    if w["pid"] and not self_admin() and elevated(w["pid"]) is not False:
        print(f"目標視窗「{w['title']}」以系統管理員執行（或權限查不到），一般權限送出的操作會被 Windows 丟掉"
              "→ 請使用者自己操作，或改用指令")
        return 3
    return 0


def fg_pid() -> int:
    ctypes, wt, u32, _, _ = _win()
    u32.GetForegroundWindow.restype = wt.HWND
    pid = wt.DWORD()
    u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value


def need_win() -> int:
    if sys.platform != "win32":
        print("操作功能只支援 Windows")
        return 2
    return 0


def after(a) -> int:
    """動作完成後依 --shot 再截一張（範圍與上一張相同），讓 Claude 確認結果。"""
    if not getattr(a, "shot", False):
        return 0
    time.sleep(max(0.0, a.wait))
    last = load_last() or {}
    return cmd_shot(argparse.Namespace(window=last.get("window"), front=False,
                                       max_width=last.get("maxWidth", 1600), out=None))


def cmd_click(a) -> int:
    if need_win():
        return 2
    x, y = to_screen(a.x, a.y, a.screen, load_last())
    w = window_at(x, y)
    if guard_target(w):
        return 3
    _, _, u32, send, mouse, _ = _inp()
    u32.SetCursorPos(x, y)
    time.sleep(0.05)
    down, up = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}[a.button]
    for _ in range(2 if a.double else 1):
        send([mouse(down), mouse(up)])
        time.sleep(0.05)
    print(f"{'雙擊' if a.double else '點擊'}（{a.button}）螢幕 {x},{y}：{w['title']}")
    return after(a)


def cmd_move(a) -> int:
    if need_win():
        return 2
    x, y = to_screen(a.x, a.y, a.screen, load_last())
    _, _, u32, _, _, _ = _inp()
    u32.SetCursorPos(x, y)
    print(f"滑鼠移到螢幕 {x},{y}")
    return after(a)


def cmd_scroll(a) -> int:
    if need_win():
        return 2
    _, _, u32, send, mouse, _ = _inp()
    if a.at:
        x, y = to_screen(*[float(v) for v in a.at.split(",")], a.screen, load_last())
        u32.SetCursorPos(x, y)
    send([mouse(0x0800, -120 * a.clicks)])  # 正數＝往下捲
    print(f"捲動 {a.clicks} 格（正數往下）")
    return after(a)


def cmd_type(a) -> int:
    if need_win():
        return 2
    _, _, _, send, _, key = _inp()
    if guard_target({"pid": fg_pid(), "title": "目前前景視窗"}):
        return 3
    if not a.keys:
        # 預設用剪貼簿貼上，不受輸入法影響；貼完放回原本的剪貼簿文字。
        # 2026-12-02 實測：注音輸入法中文模式時逐字送 Unicode，全形「：」卡在組字區跑到最後；
        # 連英數也會被吃——GalilTools 打 IHC=>-3 只收到 IHC=>（「-」「3」是注音的ㄦ與三聲）。
        old = clipboard()
        clipboard(a.text)
        send([key(0x11), key(0x56), key(0x56, flags=0x0002), key(0x11, flags=0x0002)])  # ctrl+v
        time.sleep(0.3)
        if old is not None:
            clipboard(old)
        print(f"已貼上 {len(a.text)} 個字（剪貼簿方式，原剪貼簿文字已放回）")
        return after(a)
    for ch in a.text:
        if ch == "\n":
            send([key(0x0D), key(0x0D, flags=0x0002)])
            continue
        code = ord(ch)
        send([key(0, code, 0x0004), key(0, code, 0x0004 | 0x0002)])
        time.sleep(0.005)
    print(f"已輸入 {len(a.text)} 個字")
    return after(a)


def cmd_key(a) -> int:
    if need_win():
        return 2
    _, _, _, send, _, key = _inp()
    if guard_target({"pid": fg_pid(), "title": "目前前景視窗"}):
        return 3
    for combo in a.keys:
        vks = [vk_of(k) for k in combo.split("+")]
        send([key(v) for v in vks] + [key(v, flags=0x0002) for v in reversed(vks)])
        time.sleep(0.08)
    print(f"按鍵：{' '.join(a.keys)}")
    return after(a)


def cmd_focus(a) -> int:
    if need_win():
        return 2
    w = pick(win_list(), a.window)
    if not w:
        print(f"找不到標題含「{a.window}」的視窗；先跑 list 看標題")
        return 1
    if guard_target(w):
        return 3
    win_focus(w["hwnd"])
    print(f"已切到：{w['title']}")
    return after(a)


def cmd_open(a) -> int:
    if a.args:
        subprocess.Popen([a.target, *a.args])
    elif sys.platform == "win32":
        os.startfile(a.target)  # 檔案、資料夾、網址、.msc 都交給 Windows 用預設程式開
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", a.target])
    print(f"已開啟：{a.target} {' '.join(a.args)}".rstrip())
    return after(a)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="看畫面與操作電腦：截圖、滑鼠、鍵盤、開程式")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="列出可見視窗").set_defaults(fn=cmd_list)
    s = sub.add_parser("shot", help="截圖，最後一行印出 PNG 路徑")
    s.add_argument("--window", help="視窗標題的一部分，或程序名稱（如 mmc、GalilTools）")
    s.add_argument("--front", action="store_true", help="先還原並拉到最前面")
    s.add_argument("--max-width", type=int, default=1600, help="寬度上限（0＝原尺寸）")
    s.add_argument("--out", help="輸出路徑（預設暫存資料夾 cds-screen/）")
    s.set_defaults(fn=cmd_shot)

    def act(name, fn, hlp):
        p = sub.add_parser(name, help=hlp)
        p.add_argument("--shot", action="store_true", help="做完再截一張（範圍同上一張）")
        p.add_argument("--wait", type=float, default=0.8, help="--shot 前等幾秒（預設 0.8）")
        p.set_defaults(fn=fn)
        return p

    for name, fn, hlp in (("click", cmd_click, "點擊（座標＝上一張截圖上的像素）"), ("move", cmd_move, "移動滑鼠")):
        p = act(name, fn, hlp)
        p.add_argument("x", type=float)
        p.add_argument("y", type=float)
        p.add_argument("--screen", action="store_true", help="x,y 是螢幕座標，不換算")
        if name == "click":
            p.add_argument("--button", choices=["left", "right", "middle"], default="left")
            p.add_argument("--double", action="store_true")
    p = act("scroll", cmd_scroll, "滾輪（正數往下）")
    p.add_argument("clicks", type=int)
    p.add_argument("--at", help="先把滑鼠移到 x,y（截圖座標）")
    p.add_argument("--screen", action="store_true")
    p = act("type", cmd_type, "在目前前景視窗輸入文字（預設剪貼簿貼上，不受輸入法影響）")
    p.add_argument("text")
    p.add_argument("--keys", action="store_true", help="逐字送鍵（不能貼上的欄位才用；注音中文模式會吃掉 - 3 4 6 7 等字）")
    act("key", cmd_key, "按鍵或組合鍵，如 enter、ctrl+s、alt+f4（可多個依序）").add_argument("keys", nargs="+")
    act("focus", cmd_focus, "把視窗切到最前面").add_argument("window")
    p = act("open", cmd_open, "開檔案、資料夾、網址、程式（可帶參數）")
    p.add_argument("target")
    p.add_argument("args", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
