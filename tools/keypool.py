#!/usr/bin/env python3
"""多把金鑰輪替的共用底層（0.48.0）：讀 local.json 的金鑰清單、記住「哪把金鑰的哪個模型暫時不能用、到什麼時候」。只用標準庫。

起因（使用者 2026-12-08）：「我想要把視窗設定的各金鑰可以填不只一個……當有免金鑰可用還是優先使用，再換金鑰版，金鑰版也不能用
再看看有沒有其他相同的但不同金鑰可用，直到都沒有才用其他替代金鑰」。

local.json 的 keys[名稱] 可以是字串（舊格式，一把）或字串清單（多把，依序使用）。安裝器 installer/cds/web.py 的 key_list()
是同一條規則（exe 不能 import tools/，兩邊各一份；tests/test_keypool.py 比對兩邊結果一致）。

冷卻紀錄存 <CLAUDE_HOME>/state/keypool.json：{"服務|金鑰指紋|模型": {"until": epoch 秒, "why": "原因"}}。
金鑰只存 SHA-256 前 12 碼當指紋，不存原值。
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import time
from pathlib import Path


def claude_home() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".claude"


def local_path(home: Path | None = None) -> Path:
    return (home or claude_home()) / "claude-dev-system" / "config" / "local.json"


def key_list(value) -> list[str]:
    """keys[名稱] 的值 → 金鑰清單（去空白、去空值、去重複，保留順序）。字串＝一把；清單＝多把；其他＝沒有。"""
    items = [value] if isinstance(value, str) else (value if isinstance(value, list) else [])
    out: list[str] = []
    for v in items:
        s = v.strip() if isinstance(v, str) else ""
        if s and s not in out:
            out.append(s)
    return out


def load_local(home: Path | None = None) -> dict:
    try:
        d = json.loads(local_path(home).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def load_keys(name: str, env_var: str | None = None, home: Path | None = None) -> list[str]:
    """某服務的全部金鑰：環境變數（若有，排第一）＋ local.json keys[name] 的清單。"""
    out = key_list((load_local(home).get("keys") or {}).get(name))
    if env_var and os.environ.get(env_var, "").strip():
        ev = os.environ[env_var].strip()
        out = [ev] + [k for k in out if k != ev]
    return out


def fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def key_label(keys: list[str], key: str) -> str:
    """給人看的金鑰稱呼：「金鑰#2」（不印金鑰值）。"""
    try:
        return f"金鑰#{keys.index(key) + 1}"
    except ValueError:
        return "金鑰#?"


# ---------- 太平洋時間午夜（Gemini 每日額度重置）----------
# 官方：「Requests per day (RPD) quotas reset at midnight Pacific time」（aistudio.google.com/docs/rate-limits，2026-12-08 查）。
# Windows 的 Python 常沒有 IANA 時區資料（zoneinfo 要另裝 tzdata），所以照美國夏令時間規則自己算：
# 3 月第 2 個星期日 02:00 到 11 月第 1 個星期日 02:00 是 PDT（UTC-7），其餘 PST（UTC-8）。

def _nth_sunday(year: int, month: int, n: int) -> _dt.date:
    d = _dt.date(year, month, 1)
    d += _dt.timedelta(days=(6 - d.weekday()) % 7)  # 第一個星期日
    return d + _dt.timedelta(weeks=n - 1)


def pacific_offset(utc: _dt.datetime) -> _dt.timedelta:
    """這個 UTC 時刻在美國太平洋時區的 UTC 偏移（-7 或 -8 小時）。"""
    y = utc.year
    start = _dt.datetime.combine(_nth_sunday(y, 3, 2), _dt.time(10, 0), _dt.timezone.utc)  # PST 02:00 = UTC 10:00
    end = _dt.datetime.combine(_nth_sunday(y, 11, 1), _dt.time(9, 0), _dt.timezone.utc)    # PDT 02:00 = UTC 09:00
    return _dt.timedelta(hours=-7) if start <= utc < end else _dt.timedelta(hours=-8)


def next_pacific_midnight(now: float | None = None) -> float:
    """下一個太平洋時間 00:00 的 epoch 秒。"""
    utc = _dt.datetime.fromtimestamp(time.time() if now is None else now, _dt.timezone.utc)
    local = utc + pacific_offset(utc)
    nxt_local = _dt.datetime.combine(local.date() + _dt.timedelta(days=1), _dt.time(0, 0))
    # 換回 UTC：午夜當下的偏移（換日當天午夜不會落在 02:00 切換點，用隔天中午的偏移即可）
    probe = _dt.datetime.combine(nxt_local.date(), _dt.time(12, 0), _dt.timezone.utc)
    return (nxt_local.replace(tzinfo=_dt.timezone.utc) - pacific_offset(probe)).timestamp()


# ---------- 冷卻紀錄 ----------

class Cooldown:
    """「服務|金鑰指紋|模型」→ 到期時間。模型填 "*" 代表整把金鑰（例如金鑰失效）。每次 mark 立即寫檔，多個程序同時跑也只是多試一次。"""

    def __init__(self, service: str, home: Path | None = None, now=time.time):
        self.service = service
        self.path = (home or claude_home()) / "state" / "keypool.json"
        self.now = now
        self.data = self._load()

    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _id(self, key: str, model: str = "*") -> str:
        return f"{self.service}|{fingerprint(key)}|{model}"

    def until(self, key: str, model: str = "*") -> float:
        """這把金鑰（＋模型）冷卻到幾點；0＝可用。整把金鑰的冷卻也算。"""
        t = self.now()
        best = 0.0
        for k in (self._id(key, "*"), self._id(key, model)):
            u = float((self.data.get(k) or {}).get("until") or 0)
            if u > t:
                best = max(best, u)
        return best

    def why(self, key: str, model: str = "*") -> str:
        for k in (self._id(key, model), self._id(key, "*")):
            v = self.data.get(k) or {}
            if float(v.get("until") or 0) > self.now():
                return str(v.get("why") or "")
        return ""

    def mark(self, key: str, model: str, until: float, why: str) -> None:
        self.data = self._load()  # 先讀最新（別的程序可能也寫過）
        t = self.now()
        self.data = {k: v for k, v in self.data.items() if float((v or {}).get("until") or 0) > t}  # 順便清掉過期的
        self.data[self._id(key, model)] = {"until": until, "why": why[:200]}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass  # 寫不進去只是下次多試一次，不擋主流程

    def clear(self) -> int:
        """清掉這個服務的全部冷卻紀錄（使用者確定額度已恢復時用）。回清掉幾筆。"""
        self.data = self._load()
        keep = {k: v for k, v in self.data.items() if not k.startswith(self.service + "|")}
        n = len(self.data) - len(keep)
        self.data = keep
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
        return n
