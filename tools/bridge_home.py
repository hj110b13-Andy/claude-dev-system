"""bridge-home 自動換新對話（0.75.0）。

使用者 12/24：「先手動換一次」（14:45 換成功，每步重讀約 21.9 萬 → 4.6 萬 token）→「要，重置後再做」（做成自動換：閒置且超過 15 萬 token 才換）。

bridge-home 是電腦上一直開著的背景對話（工作排程「Claude bridge channel」登入時跑 bridge-home\\start.cmd）。
對話越長，每一步都要整段重讀。這支把 start.cmd 原本直接跑的 claude 包起來看著它：

  py -3 bridge_home.py run -- --remote-control bridge-home --channels plugin:bridge@cds-local --permission-mode auto
      start.cmd 改跑這行。啟動時接回記下的那場（--resume <id>；沒有記錄時照舊 --continue；30 秒內出錯結束就開新的，
      等於原本 start.cmd 最後一行的備援，但仍在看守底下），之後每分鐘檢查一次，條件全部符合才自己換新對話；換不成就接回原本那場。
      0.75.1：看守自己出錯不結束（記 log、換到一半出錯就接回舊的）；claude 出錯結束由看守重開（1 小時內最多 3 次）；
      只有 Python 本身起不來才以非 0 結束，start.cmd 隔 60 秒重跑看守（最多 5 次），不再直接開一場沒人看守的 claude。
  py -3 bridge_home.py ready
      bridge-home 自己更新完 HANDOFF.md 後跑（hook 會在對話超過門檻時請它做）。沒有這一步就不換。
  py -3 bridge_home.py status
      印出現在的設定、對話大小、還差哪個條件。

換的條件（全部要符合）：沒關掉、對話 ≥ contextK 千 token、比這場開頭多 minGrowthK 千以上、交接在最後一則輸入之後寫好、
對話紀錄 idleMinutes 分鐘沒動、最後一則是回答完（沒有在等工具、沒有在跑背景工作、最後一句不是問句）、
5 小時用量 < maxUsagePct、7 天用量 < maxWeekUsagePct、距離上次換 ≥ minHoursBetween、今天換不到 maxPerDay 次、上次失敗後過了 failBackoffHours。
換之前再等 SETTLE_SECONDS 秒：收訊外掛剛收到、還沒送進對話的訊息會讓收訊位置或對話紀錄變動，有變就這次不換（0.75.1）。
設定：dispatch-config.json 的 bridgeSwap 段；環境變數 CDS_BRIDGE_SWAP=0 整個關掉（照舊只接回同一場，不換）。
訊息不漏：換之前記下收訊外掛讀到哪一則（state/bridge-channel-last-id.txt），關掉舊的之後改回那個值，新的那場的外掛會從那裡補收。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

NAME = "bridge-home"
SECTION = "bridgeSwap"
DEFAULTS = {
    "enabled": True,
    "contextK": 150,          # 使用者 12/24 同意的門檻（千 token）
    "minGrowthK": 50,         # 自己定的：比這場開頭至少多這麼多才換，交接本身太大時不會一直換
    "idleMinutes": 5,         # 自己定的：對話紀錄這麼久沒動才算閒置
    "minHoursBetween": 6,     # 自己定的：兩次換之間至少隔這麼久
    "maxPerDay": 3,           # 自己定的：一天最多換幾次
    "failBackoffHours": 24,   # 自己定的：換失敗後這麼久不再自動換
    "maxUsagePct": 90,        # 自己定的：5 小時用量到這裡就不換（新對話可能連第一句都回不了）
    "maxWeekUsagePct": 90,    # 0.75.1：7 天用量到這裡也不換（12/24 換的時候 7 天 99%，只看 5 小時沒擋到）；90 同 usage_guard 的 nearSevenDay
    "verifySeconds": 180,     # 新對話這麼久內要有回應，否則接回舊的
    "checkSeconds": 60,
    "askEveryMinutes": 30,    # hook 請它寫交接，同一場最多這麼久一次
    "bgHoldMinutes": 120,     # 背景指令最長 2 小時（官方）；這段時間內開了、還沒看到結束通知就當還在跑
}
PROMPT = ("This is a new bridge-home session. The supervisor tools/bridge_home.py started it automatically because the old one got too long "
          "(Andy approved automatic swaps on 12/24). Read HANDOFF.md in this folder and take over its open items. "
          "Report in one or two sentences of Traditional Chinese that you have taken over; do not ask questions.")
EARLY_EXIT_SECONDS = 30   # 0.75.1：啟動後這麼久內出錯結束＝接不回那場，改開新的（原本 start.cmd 最後一行 if errorlevel 1 做的事）
SETTLE_SECONDS = 10       # 0.75.1：換之前等這麼久確認沒有剛收到、還沒送進對話的訊息
MAX_RESTARTS = 3          # 0.75.1：claude 出錯結束，看守 1 小時內最多重開幾次
HANDOFF_MIN_BYTES = 200
READY_MAX_AGE = 15 * 60  # ready 時 HANDOFF.md 要是這麼久內改過的


# ---------- 路徑與設定 ----------

def claude_home() -> str:
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def state_dir() -> str:
    return os.path.join(claude_home(), "state")


def state_path() -> str:
    return os.path.join(state_dir(), "bridge-home.json")


def marker_path() -> str:
    return os.path.join(state_dir(), "bridge-home-ready.json")


def last_id_path() -> str:
    return os.path.join(state_dir(), "bridge-channel-last-id.txt")  # 與 bridge-channel.mjs 同一個檔


def log_path() -> str:
    return os.path.join(state_dir(), "bridge-home.log")


def home_dir() -> str:
    return os.environ.get("CDS_BRIDGE_HOME_DIR") or os.getcwd()


def project_dir(cwd: str) -> str:
    """Claude Code 存這個資料夾對話紀錄的地方：~/.claude/projects/<路徑的非英數字元換成 ->。"""
    return os.path.join(claude_home(), "projects", re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(cwd)))


def load_cfg(cwd: str | None = None) -> dict:
    out = dict(DEFAULTS)
    paths = [os.path.join(claude_home(), "claude-dev-system", "config", "dispatch-config.json")]
    if cwd:
        paths.append(os.path.join(cwd, ".claude", "dispatch-config.json"))
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                t = (json.load(f) or {}).get(SECTION) or {}
        except Exception:  # noqa: BLE001
            continue
        for k, v in DEFAULTS.items():
            x = t.get(k)
            if isinstance(v, bool):
                if isinstance(x, bool):
                    out[k] = x
            elif isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0:
                out[k] = x
    if os.environ.get("CDS_BRIDGE_SWAP", "").strip().lower() in ("0", "off", "false", "no"):
        out["enabled"] = False
    return out


def _read_json(p: str) -> dict:
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _write_json(p: str, d: dict) -> None:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = f"{p}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def load_state() -> dict:
    return _read_json(state_path())


def save_state(st: dict) -> None:
    _write_json(state_path(), st)


def log(msg: str) -> None:
    try:
        os.makedirs(state_dir(), exist_ok=True)
        p = log_path()
        if os.path.exists(p) and os.path.getsize(p) > 512 * 1024:
            os.replace(p, p + ".1")
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%m/%d %H:%M:%S')} {msg}\n")
    except OSError:
        pass


def read_last_id() -> str | None:
    try:
        with open(last_id_path(), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def write_last_id(v: str | None) -> None:
    if v is None:
        return
    os.makedirs(state_dir(), exist_ok=True)
    with open(last_id_path(), "w", encoding="utf-8") as f:
        f.write(v)


# ---------- 讀對話紀錄 ----------

def _ts(v) -> float | None:
    try:
        return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except Exception:  # noqa: BLE001
        return None


def _synthetic(d: dict) -> bool:
    m = d.get("message") if isinstance(d.get("message"), dict) else {}
    return bool(d.get("isApiErrorMessage")) or str(m.get("model") or "").startswith("<")


def _texts(content) -> list[str]:
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [x.get("text", "") for x in content if isinstance(x, dict) and x.get("type") == "text"]
    return []


def _ctx(usage: dict) -> int:
    return sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


BG_START = re.compile(r"running in background with ID:\s*([A-Za-z0-9_-]+)")
BG_DONE = re.compile(r"<task-id>\s*([A-Za-z0-9_-]+)\s*</task-id>[\s\S]*?<status>\s*(completed|failed|killed|stopped)", re.I)


def scan(path: str, now: float | None = None, bg_hold: float = 7200) -> dict:
    """讀一場對話紀錄（整份）：大小、最後一則輸入、最後一則回答、有沒有在等工具或背景工作。讀不到回 {}。"""
    now = now or time.time()
    info = {"path": path, "ctx": None, "first_ctx": None, "last_input_at": None, "last_stop": None, "last_text": "",
            "pending_tool": False, "compacted": False, "bg_running": [], "remote_ids": [], "assistant": False}
    try:
        info["mtime"] = os.path.getmtime(path)
        f = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return {}
    pending, bg = set(), {}
    with f:
        for line in f:
            try:
                d = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(d, dict):
                continue
            t = d.get("type")
            if t == "bridge-session" and d.get("bridgeSessionId") and d["bridgeSessionId"] not in info["remote_ids"]:
                info["remote_ids"].append(d["bridgeSessionId"])
            if t == "system" and d.get("subtype") == "compact_boundary":
                info["compacted"] = True
            if d.get("isSidechain") or t not in ("user", "assistant"):
                continue
            m = d.get("message") if isinstance(d.get("message"), dict) else {}
            c = m.get("content")
            if t == "assistant":
                if _synthetic(d):
                    continue
                info["assistant"] = True
                u = m.get("usage")
                if isinstance(u, dict) and _ctx(u):
                    info["ctx"] = _ctx(u)
                    info["compacted"] = False
                    if info["first_ctx"] is None:
                        info["first_ctx"] = _ctx(u)
                tx = "".join(_texts(c)).strip()
                if tx:  # 對話紀錄裡一則回答會拆成好幾行、stop_reason 不一定有寫：看到文字、後面沒有工具呼叫就算回答完
                    info["last_text"] = tx
                    info["last_stop"] = "end_turn"
                ids = {x.get("id") for x in (c or []) if isinstance(x, dict) and x.get("type") == "tool_use"} if isinstance(c, list) else set()
                if ids:
                    pending = ids
                    info["last_stop"] = "tool_use"
                    for x in c:
                        if isinstance(x, dict) and x.get("type") == "tool_use" and (x.get("input") or {}).get("run_in_background"):
                            bg[x.get("id")] = _ts(d.get("timestamp")) or now
                continue
            # user
            results = [x for x in (c or []) if isinstance(x, dict) and x.get("type") == "tool_result"] if isinstance(c, list) else []
            for x in results:
                pending.discard(x.get("tool_use_id"))
                body = x.get("content")
                body = body if isinstance(body, str) else "".join(_texts(body))
                mm = BG_START.search(body or "")
                if mm and x.get("tool_use_id") in bg:
                    bg[mm.group(1)] = bg.pop(x.get("tool_use_id"))
            text = "".join(_texts(c))
            for mm in BG_DONE.finditer(text):
                bg.pop(mm.group(1), None)
            if results or d.get("isMeta") or not text.strip() or text.lstrip().startswith("Stop hook feedback"):
                continue
            info["last_input_at"] = _ts(d.get("timestamp")) or info.get("mtime")
            info["last_stop"] = None  # 輸入之後還沒有回答
    info["pending_tool"] = bool(pending)
    info["bg_running"] = [k for k, at in bg.items() if now - at < bg_hold]
    return info


def newest_session(cwd: str, exclude=(), after: float | None = None) -> str | None:
    d = project_dir(cwd)
    try:
        files = [os.path.join(d, n) for n in os.listdir(d) if n.endswith(".jsonl")]
    except OSError:
        return None
    files = [p for p in files if os.path.basename(p)[:-6] not in exclude and (after is None or os.path.getmtime(p) >= after)]
    if not files:
        return None
    return os.path.basename(max(files, key=os.path.getmtime))[:-6]


def transcript(cwd: str, sid: str) -> str:
    return os.path.join(project_dir(cwd), sid + ".jsonl")


def asks_question(text: str) -> bool:
    t = re.sub(r"[\s*_`)）」』\]】]+$", "", text or "")
    return t.endswith(("?", "？"))


def usage_pct(kind: str = "five_hour") -> float | None:
    """usage.json 裡的用量（kind：five_hour 或 seven_day）；沒有或重置時間已過回 None。"""
    d = _read_json(os.path.join(state_dir(), "usage.json"))
    v, reset = d.get(f"{kind}_pct"), _ts(d.get(f"{kind}_resets_at"))
    if v is None or (reset is not None and reset < time.time()):
        return None
    return float(v)


# ---------- 判斷 ----------

def handoff_ok(cwd: str) -> bool:
    try:
        return os.path.getsize(os.path.join(cwd, "HANDOFF.md")) >= HANDOFF_MIN_BYTES
    except OSError:
        return False


def blockers(cfg: dict, st: dict, info: dict, cwd: str, now: float | None = None, usage: float | None = None,
             week: float | None = None) -> list[str]:
    """還不能換的原因；空串列＝可以換。"""
    now = now or time.time()
    why = []
    if not cfg["enabled"]:
        return ["自動換新對話已關閉（bridgeSwap.enabled 或 CDS_BRIDGE_SWAP=0）"]
    if not info:
        return ["讀不到這場的對話紀錄"]
    lim = cfg["contextK"] * 1000
    if info.get("compacted") or not info.get("ctx"):
        why.append("剛壓縮完或還沒有請求紀錄，不知道現在多大")
    elif info["ctx"] < lim:
        why.append(f"對話約 {info['ctx']:,} token，還沒到門檻 {lim:,}")
    elif info["ctx"] < (st.get("first_ctx") or info.get("first_ctx") or 0) + cfg["minGrowthK"] * 1000:
        why.append("比這場開頭沒多多少（交接本身就很大），換了也不會變小")
    mk = _read_json(marker_path())
    if not mk.get("at"):
        why.append("交接還沒寫好（沒有跑 ready）")
    elif info.get("last_input_at") and mk["at"] < info["last_input_at"]:
        why.append("寫好交接之後又有新的輸入，交接要重寫")
    elif mk.get("session") and st.get("current") and mk["session"] != st["current"]:
        why.append("交接是別場對話寫的")
    if not handoff_ok(cwd):
        why.append("HANDOFF.md 不在或太短")
    if now - info.get("mtime", now) < cfg["idleMinutes"] * 60:
        why.append(f"對話紀錄 {cfg['idleMinutes']} 分鐘內有動，還在做事")
    if info.get("pending_tool") or info.get("last_stop") != "end_turn":
        why.append("最後一則還沒回答完（在等工具或還沒回覆）")
    if info.get("bg_running"):
        why.append("還有背景工作在跑：" + ", ".join(info["bg_running"][:3]))
    if asks_question(info.get("last_text", "")):
        why.append("最後一句是問句，在等 Andy 回答")
    if usage is not None and usage >= cfg["maxUsagePct"]:
        why.append(f"5 小時用量 {usage:.0f}%，到 {cfg['maxUsagePct']}% 就不換")
    if week is not None and week >= cfg["maxWeekUsagePct"]:
        why.append(f"7 天用量 {week:.0f}%，到 {cfg['maxWeekUsagePct']}% 就不換")
    swaps = [s.get("at", 0) for s in st.get("swaps", []) if isinstance(s, dict)]
    if swaps and now - max(swaps) < cfg["minHoursBetween"] * 3600:
        why.append(f"上次換不到 {cfg['minHoursBetween']} 小時")
    if sum(1 for a in swaps if now - a < 86400) >= cfg["maxPerDay"]:
        why.append(f"24 小時內已換 {cfg['maxPerDay']} 次")
    if st.get("last_fail_at") and now - st["last_fail_at"] < cfg["failBackoffHours"] * 3600:
        why.append(f"上次換失敗，{cfg['failBackoffHours']} 小時內不再自動換")
    return why


def handoff_reason(payload: dict, now: float | None = None) -> str | None:
    """usage_guard 的 Stop hook 呼叫（只在 bridge-home，環境變數 CDS_BRIDGE_HOME=1）：對話超過門檻、交接還沒寫好時請它寫。"""
    now = now or time.time()
    if os.environ.get("CDS_BRIDGE_HOME") != "1" or payload.get("stop_hook_active") or payload.get("agent_id"):
        return None
    cwd = payload.get("cwd") or home_dir()
    cfg = load_cfg(cwd)
    info = scan(payload.get("transcript_path") or "", now, cfg["bgHoldMinutes"] * 60)
    st = load_state()
    if not cfg["enabled"] or not info or info.get("compacted") or not info.get("ctx"):
        return None
    lim = cfg["contextK"] * 1000
    if info["ctx"] < lim or info["ctx"] < (st.get("first_ctx") or info.get("first_ctx") or 0) + cfg["minGrowthK"] * 1000:
        return None
    if info.get("bg_running") or asks_question(info.get("last_text", "")):
        return None  # 還在做事或在等 Andy：下一輪再請它寫
    week = usage_pct("seven_day")
    if week is not None and week >= cfg["maxWeekUsagePct"]:
        return None  # 0.75.1：7 天用量快滿時不會換（可能好幾天），不請它寫交接，省 token
    mk = _read_json(marker_path())
    if mk.get("at") and (not info.get("last_input_at") or mk["at"] >= info["last_input_at"]):
        return None
    if now - (st.get("handoff_asked_at") or 0) < cfg["askEveryMinutes"] * 60:
        return None
    st["handoff_asked_at"] = now
    save_state(st)
    tool = os.path.abspath(__file__).replace("\\", "/")
    return (f"【交接後換新對話（hook）】這場 bridge-home 對話約 {round(info['ctx'] / 10000)} 萬 token，已超過自動換新對話的門檻 "
            f"{cfg['contextK'] // 10} 萬。現在只做兩件事：1. 更新本資料夾的 HANDOFF.md（做了什麼、沒做完什麼、在等誰回什麼、下一步），"
            f"2. 跑 `py -3 \"{tool}\" ready`。做完用一句話說交接已更新就結束，不要問問題。"
            f"換新對話由背景程式在閒置 {cfg['idleMinutes']} 分鐘後自己做，你不用、也不要自己關掉或開新對話。")


# ---------- 指令：ready／status ----------

def cmd_ready(cwd: str) -> int:
    p = os.path.join(cwd, "HANDOFF.md")
    try:
        size, mt = os.path.getsize(p), os.path.getmtime(p)
        with open(p, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        print(f"找不到 {p}：先寫交接再跑 ready")
        return 1
    if size < HANDOFF_MIN_BYTES:
        print(f"HANDOFF.md 只有 {size} 位元組，太短：寫清楚做了什麼、沒做完什麼、下一步")
        return 1
    if time.time() - mt > READY_MAX_AGE:
        print("HANDOFF.md 超過 15 分鐘沒改：先更新交接再跑 ready")
        return 1
    st = load_state()
    _write_json(marker_path(), {"at": time.time(), "sha256": sha, "size": size, "session": st.get("current")})
    print(f"交接已登記（{size} 位元組）。閒置 {load_cfg(cwd)['idleMinutes']} 分鐘後背景程式會換新對話，不用自己換。")
    return 0


def cmd_status(cwd: str) -> int:
    cfg, st = load_cfg(cwd), load_state()
    sid = st.get("current") or newest_session(cwd)
    info = scan(transcript(cwd, sid), bg_hold=cfg["bgHoldMinutes"] * 60) if sid else {}
    print(json.dumps({"config": cfg, "current": sid, "remote": (info.get("remote_ids") or [None])[-1], "ctx": info.get("ctx"),
                      "previous": st.get("previous"), "swaps": st.get("swaps", [])[-5:], "last_fail": st.get("last_fail")},
                     ensure_ascii=False, indent=1))
    why = blockers(cfg, st, info, cwd, usage=usage_pct(), week=usage_pct("seven_day"))
    print("可以換" if not why else "還不換：\n- " + "\n- ".join(why))
    return 0


# ---------- 程序操作（測試會換掉） ----------

class Ops:
    """真的開關程序。Windows：taskkill /T 連收訊外掛一起關；找 bridge-home 程序用 PowerShell 查命令列。"""
    win = os.name == "nt"

    def now(self) -> float:
        return time.time()

    def sleep(self, s: float) -> None:
        time.sleep(s)

    def spawn(self, args: list[str], cwd: str, env: dict):
        kw = {} if self.win else {"start_new_session": True}
        return subprocess.Popen(args, cwd=cwd, env=env, **kw)

    def kill_tree(self, pid: int) -> None:
        if self.win:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            import signal
            try:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            except OSError:
                pass

    def instances(self, name: str) -> list[int]:
        """所有 `--remote-control <name>` 的 claude 程序（不分是不是自己開的）。"""
        key = f"--remote-control {name}"
        out = []
        if self.win:
            ps = ("Get-CimInstance Win32_Process -Filter \"Name='claude.exe'\" | "
                  "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
            try:
                r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60,
                                   encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                lines = r.stdout.splitlines()
            except (OSError, subprocess.TimeoutExpired):
                return []
            for ln in lines:
                pid, _, cmd = ln.partition("\t")
                if key in cmd and pid.strip().isdigit():
                    out.append(int(pid))
            return out
        for p in os.listdir("/proc") if os.path.isdir("/proc") else []:
            if not p.isdigit():
                continue
            try:
                with open(f"/proc/{p}/cmdline", "rb") as f:
                    argv = f.read().decode("utf-8", "replace").split("\0")
            except OSError:
                continue
            # 看守自己（python bridge_home.py run -- --remote-control ...）不算；只看程式名，
            # 新對話的開場提示裡也有 bridge_home.py 字樣（雲端實測：整行比對會把換到一半留下的那場漏掉）
            if key in " ".join(argv) and not any(a.endswith("bridge_home.py") for a in argv[:2]):
                out.append(int(p))
        return out

    def notify(self, text: str, kind: str) -> None:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import bridge  # noqa: PLC0415
            bridge.say(text, "pc", kind)
        except Exception as e:  # noqa: BLE001
            log(f"通知失敗：{e!r}")


# ---------- 看守 ----------

class Supervisor:
    def __init__(self, extra: list[str], cwd: str, ops: Ops | None = None, claude: str | None = None):
        self.extra, self.cwd, self.ops = list(extra), cwd, ops or Ops()
        self.claude = claude or shutil.which("claude") or "claude"
        self.child = None
        self._adopt_later = None
        self.env = dict(os.environ, CDS_BRIDGE_HOME="1", CDS_BRIDGE_HOME_DIR=cwd)
        m = re.search(r"--remote-control\s+(\S+)", " ".join(self.extra))
        self.name = m.group(1) if m else NAME

    def _start(self, how: list[str]):
        args = [self.claude] + how + self.extra
        log("啟動：" + " ".join(a if len(a) < 60 else a[:57] + "..." for a in args))
        self.child = self.ops.spawn(args, self.cwd, self.env)
        return self.child

    def _stop_all(self) -> None:
        if self.child is not None and self.child.poll() is None:
            self.ops.kill_tree(self.child.pid)
            try:
                self.child.wait(timeout=15)
            except Exception:  # noqa: BLE001
                pass
        for pid in self.ops.instances(self.name):  # 同時只能有一個 bridge-home：沒關乾淨的也關掉
            log(f"還有 bridge-home 程序 {pid}，關掉")
            self.ops.kill_tree(pid)
        self.ops.sleep(3)

    def _candidates(self) -> list[list[str]]:
        """啟動順序：記下的那場（--resume）或資料夾最新那場（--continue），出錯再開新的（原本 start.cmd 最後一行）。"""
        cur = load_state().get("current")
        if cur and os.path.exists(transcript(self.cwd, cur)):
            first = [["--resume", cur]]
        elif newest_session(self.cwd):
            first = [["--continue"]]
        else:
            first = []
        return first + [[]]

    def _survives(self) -> bool:
        """剛開的 claude 撐過 EARLY_EXIT_SECONDS；中途以非 0 結束回 False（0 結束照原本：看守跟著結束，不算接不回）。"""
        t0 = self.ops.now()
        while self.ops.now() - t0 < EARLY_EXIT_SECONDS:
            self.ops.sleep(5)
            code = self.child.poll()
            if code is not None:
                return code == 0
        return True

    def _launch(self) -> None:
        cur = load_state().get("current")
        cands = self._candidates()
        for i, how in enumerate(cands):
            self._start(how)
            if i == len(cands) - 1 or self._survives():
                break
            log(f"{' '.join(how)} 啟動後馬上出錯結束（{self.child.poll()}），改開新的")
        if not cur or how != ["--resume", cur]:
            self._adopt_later = self.ops.now()  # 沒有接回記下的那場：之後把實際開的那場記成目前這場
            self._adopt_new_only = how == []    # 開新的：只認這之後才有的對話紀錄（不要記成接不回的那場）

    def _kill_strays(self) -> None:
        """看守啟動或重開前：還開著的 bridge-home 都不在看守底下（看守被關掉留下的、舊版 start.cmd 開的），關掉，同時只留一個。"""
        strays = [p for p in self.ops.instances(self.name) if self.child is None or p != self.child.pid]
        for pid in strays:
            log(f"還有沒人看守的 bridge-home 程序 {pid}，關掉")
            self.ops.kill_tree(pid)
        if strays:
            self.ops.sleep(3)

    def _recover_swap(self) -> bool:
        """上次換到一半看守出錯或被關掉（state 還留著 swapping）：收訊位置改回換之前、目前這場改回舊的、算一次失敗。"""
        st = load_state()
        sw = st.pop("swapping", None)
        if not isinstance(sw, dict):
            return False
        write_last_id(sw.get("keep_id"))
        old = sw.get("old") or st.get("current")
        st.update(current=old, last_fail_at=self.ops.now(), last_fail="換到一半看守出錯或被關掉")
        save_state(st)
        log(f"上次換到一半中斷，接回舊對話 {old}")
        self.ops.notify(f"bridge-home 上次換新對話到一半中斷（看守出錯或被關掉），已接回原本那場 {old}；"
                        f"{load_cfg(self.cwd)['failBackoffHours']} 小時內不再自動換。紀錄在 ~/.claude/state/bridge-home.log。", "msg")
        return True

    def start(self) -> None:
        self._recover_swap()
        self._kill_strays()
        self._launch()

    def _adopt(self) -> None:
        """第一次用這支（還沒記下是哪一場）：把這個資料夾最新那場記成目前這場。"""
        t0 = getattr(self, "_adopt_later", None)
        if t0 is None:
            return
        sid = newest_session(self.cwd, after=(t0 - 1) if getattr(self, "_adopt_new_only", False) else None)
        if sid and self.ops.now() - t0 > 30:
            st = load_state()
            st["current"] = sid
            info = scan(transcript(self.cwd, sid))
            st["first_ctx"] = info.get("first_ctx")
            save_state(st)
            log(f"記下目前這場：{sid}")
            self._adopt_later = None

    def tick(self) -> bool:
        """檢查一次；回 False＝claude 自己結束了，看守也結束（跟原本 start.cmd 一樣）。"""
        if self.child is None or self.child.poll() is not None:
            return False
        self._adopt()
        cfg, st = load_cfg(self.cwd), load_state()
        cur = st.get("current")
        if not cur or not cfg["enabled"]:
            return True
        info = scan(transcript(self.cwd, cur), self.ops.now(), cfg["bgHoldMinutes"] * 60)
        why = blockers(cfg, st, info, self.cwd, self.ops.now(), usage_pct(), usage_pct("seven_day"))
        if not why:
            self.swap(cfg, st, info)
        return True

    def swap(self, cfg: dict, st: dict, info: dict) -> None:
        old = st["current"]
        keep_id = read_last_id()  # 這之後才收到的訊息，舊的那場不算處理過：改回這個值讓新的那場補收
        old_remote = (info.get("remote_ids") or [None])[-1]
        # 0.75.1：收訊外掛記下讀到哪一則之後約 1.5 秒才把訊息送進對話；這段時間對話紀錄看起來還是閒置，
        # 這時換會把那則當成處理過而漏掉（雲端實測重現）。等一下再看：收訊位置或對話紀錄有變就這次不換。
        self.ops.sleep(SETTLE_SECONDS)
        try:
            moved = os.path.getmtime(info.get("path") or "") != info.get("mtime")
        except OSError:
            moved = True
        if moved or read_last_id() != keep_id:
            log("準備換新對話時又收到訊息或對話有動，這次不換")
            return
        log(f"開始換新對話：舊 {old}（{info.get('ctx'):,} token），收訊停在 {keep_id}")
        st["swapping"] = {"at": self.ops.now(), "old": old, "keep_id": keep_id}  # 看守中途出錯或被關掉時，下次靠這筆接回舊的
        save_state(st)
        self._stop_all()
        write_last_id(keep_id)
        t0 = self.ops.now()
        self._start([PROMPT])
        new, new_info = None, {}
        while self.ops.now() - t0 < cfg["verifySeconds"]:
            self.ops.sleep(5)
            if self.child.poll() is not None:
                break
            sid = newest_session(self.cwd, exclude=(old,), after=t0 - 1)
            if sid:
                new_info = scan(transcript(self.cwd, sid))
                if new_info.get("assistant"):
                    new = sid
                    break
        st = load_state()
        st.pop("swapping", None)
        if new and self.child.poll() is None:
            rec = {"at": self.ops.now(), "old": old, "new": new, "old_ctx": info.get("ctx"), "new_ctx": new_info.get("first_ctx"),
                   "old_remote": old_remote, "new_remote": (new_info.get("remote_ids") or [None])[-1]}
            st.update(current=new, previous=old, first_ctx=new_info.get("first_ctx"), handoff_asked_at=0)
            st["swaps"] = (st.get("swaps") or [])[-19:] + [rec]
            save_state(st)
            try:
                os.remove(marker_path())
            except OSError:
                pass
            log(f"換好了：新 {new}（第一次 {new_info.get('first_ctx')} token，遠端 {rec['new_remote']}）")
            self.ops.notify(f"bridge-home 已自動換新對話：約 {round((info.get('ctx') or 0) / 10000)} 萬 → "
                            f"{round((new_info.get('first_ctx') or 0) / 10000)} 萬 token。新遠端對話 {rec['new_remote'] or '（還沒讀到）'}；"
                            f"舊的 {old_remote or old} 已離線、保留。", "status")
            return
        reason = "新對話自己結束了" if self.child.poll() is not None else f"新對話 {cfg['verifySeconds']} 秒內沒有回應"
        log(f"換失敗（{reason}），接回舊對話 {old}")
        self._stop_all()
        write_last_id(keep_id)
        self._start(["--resume", old])
        st.update(current=old, last_fail_at=self.ops.now(), last_fail=reason)
        save_state(st)
        self.ops.notify(f"bridge-home 自動換新對話失敗（{reason}），已接回原本那場 {old_remote or old}；"
                        f"{cfg['failBackoffHours']} 小時內不再自動換。紀錄在 ~/.claude/state/bridge-home.log。", "msg")

    def _alive(self) -> bool:
        return self.child is not None and self.child.poll() is None

    def restart(self) -> None:
        """claude 出錯結束或看守換到一半出錯：關乾淨、接回目前這場（接不回開新的），一樣在看守底下。"""
        if self._alive():
            self.ops.kill_tree(self.child.pid)
        self._recover_swap()
        self._kill_strays()
        self._launch()

    def run(self) -> int:
        """0.75.1：看守自己出錯不結束；claude 出錯結束由看守重開（1 小時內最多 MAX_RESTARTS 次），只有 claude 正常結束（0）看守才結束。"""
        restarts, errors = [], 0
        try:
            self.start()
        except Exception as e:  # noqa: BLE001
            log(f"啟動出錯：{e!r}")
        while True:
            try:
                alive = self.tick()
                errors = 0
            except Exception as e:  # noqa: BLE001
                errors += 1
                log(f"看守檢查出錯（第 {errors} 次）：{e!r}")
                if errors == 5:
                    self.ops.notify("bridge-home 看守連續 5 次檢查出錯，這段時間不會自動換新對話，claude 照常在跑。"
                                    "紀錄在 ~/.claude/state/bridge-home.log。", "msg")
                alive = self._alive() and "swapping" not in load_state()  # 換到一半出錯：當成要重開，接回舊的
            if alive:
                self.ops.sleep(load_cfg(self.cwd)["checkSeconds"])
                continue
            code = self.child.poll() if self.child is not None else None
            if code == 0 and "swapping" not in load_state():
                log("claude 結束（0），看守也結束")
                return 0
            now = self.ops.now()
            restarts = [t for t in restarts if now - t < 3600]
            if len(restarts) >= MAX_RESTARTS:
                log(f"claude 1 小時內出錯結束 {MAX_RESTARTS} 次，看守不再重開")
                self.ops.notify(f"bridge-home 1 小時內出錯結束 {MAX_RESTARTS} 次，已停止重開（不留下沒人看守的對話）；"
                                "重開機或重跑排程「Claude bridge channel」會再啟動。紀錄在 ~/.claude/state/bridge-home.log。", "msg")
                return 0
            restarts.append(now)
            log(f"claude 結束（{code}），看守重新開（1 小時內第 {len(restarts)} 次）")
            self.ops.sleep(10)
            try:
                self.restart()
            except Exception as e:  # noqa: BLE001
                log(f"重開出錯：{e!r}")


def _single_instance():
    """同一台電腦只跑一個看守：鎖住 state/bridge-home.lock，鎖不到就是已經有一個在跑。回傳要一直開著的檔案。"""
    os.makedirs(state_dir(), exist_ok=True)
    f = open(os.path.join(state_dir(), "bridge-home.lock"), "a+")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description="bridge-home 自動換新對話")
    ap.add_argument("cmd", choices=("run", "ready", "status"))
    a = ap.parse_args(argv)
    cwd = home_dir()
    if a.cmd == "ready":
        return cmd_ready(cwd)
    if a.cmd == "status":
        return cmd_status(cwd)
    lock = _single_instance()
    if lock is None:
        print("已經有一個 bridge-home 看守在跑")
        return 0  # 0.75.1：不算出錯，start.cmd 不重跑、不另開 claude
    try:
        return Supervisor(extra, cwd).run()
    except Exception as e:  # noqa: BLE001 — 0.75.1：真的意外才以 1 結束，start.cmd 隔 60 秒重跑看守
        log(f"看守意外結束：{e!r}")
        return 1
    finally:
        lock.close()


if __name__ == "__main__":
    sys.exit(main())
