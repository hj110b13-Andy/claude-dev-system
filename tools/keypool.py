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

    def keys_status(self) -> dict[str, tuple[float, str]]:
        """{「指紋|模型」: (到期, 原因)}：這個服務目前還在冷卻的紀錄（給 status 指令用）。"""
        t = self.now()
        out = {}
        for k, v in self._load().items():
            if k.startswith(self.service + "|") and float((v or {}).get("until") or 0) > t:
                out[k.split("|", 1)[1]] = (float(v["until"]), str(v.get("why") or ""))
        return out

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


# ---------- 測試額度上限（0.49.0）----------
# 使用者 2026-12-08：「新增一個規則是若要測試的話，最多只能用總用量的20%，避免影響到真正要使用的時候」（確認：指外部金鑰額度，
# 各服務、各金鑰分開算）。測試時設環境變數 CDS_KEY_TEST=1，本模組依下表記次數，超過額度的 20% 就不給用那一把。
TEST_ENV = "CDS_KEY_TEST"
TEST_SHARE = 0.20
# 服務 → [(模型前綴或 "*", 次數, 週期 day／month／hour)]。數字的來源寫在旁邊；不知道的不列（不在表上＝每個週期只給測 1 次）。
QUOTAS: dict[str, list[tuple[str, int, str]]] = {
    # Gemini 免費層每日請求數：使用者帳號 AI Studio Rate limit 頁（2026-12-04 記於 skills/cds-doc-translate；2026-11-01 記於 rules/web-sources.md；
    # 2026-12-22 再讀一次：前 6 個相同，補 gemini_pool 標免費但沒列的 2.5-flash-lite 20、gemma-4（26B／31B）14.4K）
    "gemini": [("gemini-4-hydrogen", 20, "day"), ("gemini-3.8-flash", 20, "day"), ("gemini-3.6-flash", 20, "day"),
               ("gemini-3-flash", 20, "day"), ("gemini-3.5-flash-lite", 500, "day"), ("gemini-3.1-flash-lite", 500, "day"),
               ("gemini-2.5-flash-lite", 20, "day"), ("gemma-4", 14400, "day")],
    # 以下為 config/web-sources.json localKeys 與 rules/web-sources.md 記載的免費額度
    "tavily": [("*", 1000, "month")], "firecrawl": [("*", 1000, "month")], "context7": [("*", 1000, "month")],
    "exa": [("*", 2500, "month")],          # 每月 $10 ≈ 2,500 次 Lite 搜尋
    "youtube": [("*", 100, "day")],         # 每天 10,000 單位，一次 search 100 單位 → 以 100 次計（最保守）
    "cwa": [("*", 20000, "day")], "moenv": [("*", 5000, "day")], "openaq": [("*", 2000, "hour")],
    "tdx_id": [("*", 4500, "month")],
    # 0.54.0（AI-Search-Fetch 測試額度擴到所有服務時補）：
    # Groq 免費方案 openai/gpt-oss-120b、gpt-oss-20b、qwen/qwen3.8-27b 都是每天 1K 次（console.groq.com/docs/rate-limits，2026-12-09 查）
    "groq": [("*", 1000, "day")],
    # SerpApi 免費方案每月 250 次（serpapi.com/pricing，2026-12-09 查）
    "serpapi": [("*", 250, "month")],
    # OpenRouter 免費模型每天 50 次（沒買過點數時；AI-Search-Fetch config/providers.json 記載，官方 limits 頁的數字 2026-12-09 抓不到）
    "openrouter": [("*", 50, "day")],
}


def test_mode() -> bool:
    return os.environ.get(TEST_ENV, "").strip() not in ("", "0", "false", "no")


def _period_id(period: str, now: float) -> str:
    if period == "day":  # Google 系的每日額度以太平洋時間換日
        utc = _dt.datetime.fromtimestamp(now, _dt.timezone.utc)
        return (utc + pacific_offset(utc)).strftime("d%Y-%m-%d")
    t = _dt.datetime.fromtimestamp(now, _dt.timezone.utc)
    return t.strftime("m%Y-%m") if period == "month" else t.strftime("h%Y-%m-%d-%H")


class TestBudget:
    """測試用量記帳：每個「服務|金鑰指紋|模型|週期」最多用額度的 20%（向下取整，至少 1 次）。存 <CLAUDE_HOME>/state/keypool-test.json。
    learned：實際撞到上限時從回應讀到的真實額度（例如 Gemini 429 的 quotaValue），優先於 QUOTAS。"""

    def __init__(self, service: str, home: Path | None = None, now=time.time):
        self.service = service
        self.path = (home or claude_home()) / "state" / "keypool-test.json"
        self.now = now

    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, d: dict) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def quota(self, model: str = "*") -> tuple[int, str] | None:
        learned = (self._load().get("learned") or {}).get(f"{self.service}|{model}")
        if learned:
            return int(learned[0]), str(learned[1])
        for prefix, n, period in sorted(QUOTAS.get(self.service, []), key=lambda r: -len(r[0])):
            if prefix == "*" or model.startswith(prefix):
                return n, period
        return None

    def learn(self, model: str, limit: int, period: str = "day") -> None:
        d = self._load()
        d.setdefault("learned", {})[f"{self.service}|{model}"] = [int(limit), period]
        self._save(d)

    def cap(self, model: str = "*") -> tuple[int, str]:
        q = self.quota(model)
        if not q:
            return 1, "day"  # 不知道額度：每天只給測 1 次
        return max(1, int(q[0] * TEST_SHARE)), q[1]

    def _id(self, key: str, model: str) -> str:
        return f"{self.service}|{fingerprint(key)}|{model}|{_period_id(self.cap(model)[1], self.now())}"

    def used(self, key: str, model: str = "*") -> int:
        return int((self._load().get("used") or {}).get(self._id(key, model), 0))

    def allow(self, key: str, model: str = "*") -> bool:
        return self.used(key, model) < self.cap(model)[0]

    # ---- 以指紋操作（0.54.0）：部署到雲端的專案只回報金鑰指紋，測試腳本用這幾個方法記進同一本帳 ----

    def _id_fp(self, fp: str, model: str) -> str:
        return f"{self.service}|{fp}|{model}|{_period_id(self.cap(model)[1], self.now())}"

    def used_fp(self, fp: str, model: str = "*") -> int:
        return int((self._load().get("used") or {}).get(self._id_fp(fp, model), 0))

    def spend_fp(self, fp: str, model: str = "*") -> None:
        d = self._load()
        used = d.setdefault("used", {})
        cur = {_period_id(p, self.now()) for p in ("day", "month", "hour")}
        d["used"] = used = {k: v for k, v in used.items() if k.rsplit("|", 1)[-1] in cur}
        i = self._id_fp(fp, model)
        used[i] = int(used.get(i, 0)) + 1
        self._save(d)

    @staticmethod
    def blocked_all(home: Path | None = None, now=time.time) -> list[str]:
        """帳本裡本期已用到上限的「服務|指紋|模型」（所有服務；給專案的測試請求當擋單）。"""
        tb0 = TestBudget("_", home, now)
        out = []
        for k, n in (tb0._load().get("used") or {}).items():
            parts = k.split("|")
            if len(parts) != 4:
                continue
            tb = TestBudget(parts[0], home, now)
            if k == tb._id_fp(parts[1], parts[2]) and int(n) >= tb.cap(parts[2])[0]:
                out.append("|".join(parts[:3]))
        return sorted(out)

    def spend(self, key: str, model: str = "*") -> None:
        d = self._load()
        used = d.setdefault("used", {})
        cur = {_period_id(p, self.now()) for p in ("day", "month", "hour")}
        d["used"] = used = {k: v for k, v in used.items() if k.rsplit("|", 1)[-1] in cur}  # 只留本期的
        i = self._id(key, model)
        used[i] = int(used.get(i, 0)) + 1
        self._save(d)


# ---------- 指令 ----------

def main(argv=None) -> int:
    """py -3 keypool.py status：每個服務有幾把金鑰、哪把在冷卻、測試額度用了多少（不印金鑰值）。"""
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    keys = load_local().get("keys") or {}
    print(f"金鑰（{local_path()}；測試模式 {TEST_ENV}={'1，測試最多用各額度的 20%' if test_mode() else '未設'}）")
    for name in sorted(keys):
        ks = key_list(keys[name])
        if not ks:
            continue
        cd, tb = Cooldown(name), TestBudget(name)
        cold = cd.keys_status()
        cap, period = tb.cap()
        print(f"- {name}：{len(ks)} 把；測試上限每把每{ {'day': '天', 'month': '月', 'hour': '小時'}[period] } {cap} 次")
        for k in ks:
            fp = fingerprint(k)
            rows = [f"{m} 冷卻到 {time.strftime('%m-%d %H:%M', time.localtime(u))}（{w}）" for (km, (u, w)) in cold.items()
                    for fpm, m in [km.split("|", 1)] if fpm == fp]
            print(f"    {key_label(ks, k)}：" + ("；".join(rows) if rows else "可用") + f"；本期測試已用 {tb.used(k)} 次")
    print("Gemini 各模型的順序與冷卻：py -3 gemini_pool.py status")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
