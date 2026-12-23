"""電腦、雲端、Duet 共用訊息管道（0.71.8，任何專案都能用）。

使用者 12/23：「你們的共用溝通地方有傳訊息就要馬上了」「可以用在全專案，不限於這個嗎?」。
訊息送到 Cloudflare Worker stockweb-mis 的 /bridge（Stock-web scripts/cloud/mis-worker.js，Durable Object 免費方案），
權杖從私人 repo hj110b13-Andy/secrets 的 stock-web/bridge.env 讀（gh api），不印出。

用法：
  py -3 bridge.py say "<一句話>" [--from pc|cloud|duet]   傳訊（雲端用 python3）
  py -3 bridge.py listen --once                          等到一則新訊息就印出並結束（背景指令用）
收訊最好用 channel 外掛 bridge@cds-local（bridge-plugin/，沒有時效）；說明在 docs/cloud.md「共用訊息管道」。
"""
from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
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


def say(text: str, sender: str | None = None) -> int:
    tok = token()
    if not tok:
        print("讀不到 bridge 權杖（雲端先 add_repo 掛上 hj110b13-Andy/secrets）")
        return 1
    req = urllib.request.Request(f"https://{HOST}/bridge", data=text.encode("utf-8"), method="POST",
                                 headers={"X-Bridge-Token": tok, "X-From": (sender or default_from())[:40],
                                          "Content-Type": "text/plain; charset=utf-8", "User-Agent": "cds-bridge"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(r.read().decode("utf-8", "replace").strip())
            return 0
    except Exception as e:  # noqa: BLE001
        print(f"傳送失敗：{e}")
        return 1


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
    q = sub.add_parser("listen")
    q.add_argument("--once", action="store_true", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "say":
        return say(" ".join(a.text), a.sender)
    return listen_once()


if __name__ == "__main__":
    sys.exit(main())
