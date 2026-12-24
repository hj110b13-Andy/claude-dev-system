"""電腦、雲端、Duet 共用訊息管道（0.71.8，任何專案都能用）。

使用者 12/23：「你們的共用溝通地方有傳訊息就要馬上了」「可以用在全專案，不限於這個嗎?」。
訊息送到 Cloudflare Worker stockweb-mis 的 /bridge（Stock-web scripts/cloud/mis-worker.js，Durable Object 免費方案），
權杖從私人 repo hj110b13-Andy/secrets 的 stock-web/bridge.env 讀（gh api），不印出。

用法：
  py -3 bridge.py say "<一句話>" [--from pc|cloud|duet]   傳訊（雲端用 python3）
  py -3 bridge.py listen --once                          等到一則新訊息就印出並結束（背景指令用）
  py -3 bridge.py recent [筆數]                           最近動態（各對話自動回報的狀態＋訊息）
收訊最好用 channel 外掛 bridge@cds-local（bridge-plugin/，沒有時效）；說明在 docs/cloud.md「共用訊息管道」。
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
import urllib.request

HOST = os.environ.get("MIS_RELAY_HOST", "stockweb-mis.ai-search-fetch.workers.dev")
SECRETS = os.environ.get("STOCKWEB_SECRETS_REPO", "hj110b13-Andy/secrets")


def token() -> str:
    try:
        r = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github.raw", f"repos/{SECRETS}/contents/stock-web/bridge.env"],
                           capture_output=True, text=True, encoding="utf-8", timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return ""
    for line in (r.stdout or "").splitlines():
        if line.startswith("BRIDGE_TOKEN="):
            return line.split("=", 1)[1].strip()
    return ""


def default_from() -> str:
    if os.environ.get("BRIDGE_FROM"):
        return os.environ["BRIDGE_FROM"]
    if os.environ.get("CLAUDE_CODE_REMOTE", "").lower() == "true":
        return "cloud"
    return "linux" if platform.system() == "Linux" else "pc"


def say(text: str, sender: str | None = None, kind: str = "msg") -> int:
    tok = token()
    if not tok:
        print("讀不到 bridge 權杖（雲端先 add_repo 掛上 hj110b13-Andy/secrets）")
        return 1
    req = urllib.request.Request(f"https://{HOST}/bridge", data=text.encode("utf-8"), method="POST",
                                 headers={"X-Bridge-Token": tok, "X-From": (sender or default_from())[:40], "X-Kind": kind,
                                          "Content-Type": "text/plain; charset=utf-8", "User-Agent": "cds-bridge"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            out = r.read().decode("utf-8", "replace").strip()
    except Exception as e:  # noqa: BLE001
        print(f"傳送失敗：{e}")
        return 1
    mark_said(out)
    print(out)
    return 0


def said_dir() -> str:
    return os.path.join(os.path.dirname(feed_path()), "bridge-said")


def mark_said(reply: str) -> None:
    """0.74.0：記下這則是哪個 Claude 程序送的，收訊外掛才不會把自己說的話又送回來叫醒自己（每次多一次請求）。記不了就算了，只是照舊多叫醒一次。"""
    pid = os.environ.get("CLAUDE_PID") or ""
    try:
        mid = json.loads(reply)["id"]
        if not pid.isdigit() or not isinstance(mid, int):
            return
        d = said_dir()
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, str(mid)), "w", encoding="utf-8") as f:
            f.write(pid)
        old = time.time() - 86400
        for n in os.listdir(d):
            p = os.path.join(d, n)
            if n.isdigit() and os.path.getmtime(p) < old:
                os.remove(p)
    except (OSError, ValueError, KeyError, TypeError):
        pass


def feed_path() -> str:
    return os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"), "state", "bridge-recent.json")


def save_feed(rows) -> None:
    """0.73.0：給 hook 帶入「其他 Claude 現況」用；先寫暫存檔再換名，讀的人不會讀到一半。"""
    p = feed_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = f"{p}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"rows": rows}, f, ensure_ascii=False)
    os.replace(tmp, p)


def recent(n: int = 30, save: bool = False) -> int:
    """0.72.0：最近動態（各對話自動狀態＋訊息），被問「誰在做什麼」或開工前當下查。"""
    import datetime as dt
    tok = token()
    if not tok:
        print("讀不到 bridge 權杖（雲端先 add_repo 掛上 hj110b13-Andy/secrets）")
        return 1
    req = urllib.request.Request(f"https://{HOST}/bridge/recent?n={n}", headers={"X-Bridge-Token": tok, "User-Agent": "cds-bridge"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            rows = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"讀取失敗：{e}")
        return 1
    if save:
        save_feed(rows)
        return 0
    tz = dt.timezone(dt.timedelta(hours=8))
    for m in rows:
        t = dt.datetime.fromtimestamp(m["id"] / 1000, tz).strftime("%m/%d %H:%M:%S")
        print(t, f"[{m.get('from')}]", "（狀態）" if m.get("kind") == "status" else "", m.get("text", ""))
    return 0


def listen_once() -> int:
    """交給 node 跑（Node 22+ 內建 WebSocket；Python 標準庫沒有）。"""
    js = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bridge-plugin", "bridge", "bridge-channel.mjs")
    return subprocess.call(["node", js, "--once"])


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description="共用訊息管道")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("say")
    p.add_argument("text", nargs="+")
    p.add_argument("--from", dest="sender")
    p.add_argument("--kind", choices=("msg", "status"), default="msg", help="status＝自動狀態，不叫醒收訊的 Claude")
    rc = sub.add_parser("recent")
    rc.add_argument("n", nargs="?", type=int, default=30)
    rc.add_argument("--save", action="store_true", help="存到 state/bridge-recent.json 給 hook 用，不印")
    q = sub.add_parser("listen")
    q.add_argument("--once", action="store_true", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "say":
        return say(" ".join(a.text), a.sender, a.kind)
    if a.cmd == "recent":
        return recent(a.n, a.save)
    return listen_once()


if __name__ == "__main__":
    sys.exit(main())
