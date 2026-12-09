#!/usr/bin/env python3
"""Gemini 多金鑰、多模型輪替（0.48.0）。只用標準庫。doctrans、video ask 都從這裡呼叫 Gemini，不各自寫切換邏輯。

使用者需求（2026-12-08）：「gemini 都優先使用適合使用且免費版能用的最高等模型，若額度用完不能用就直接換試下一把金鑰，
直到每把金鑰的最高等模型都用完再用下一等模型，以此類推」「各家模型可能隨時都會更新，所以要用成會去看當下的實際狀況」。

順序：模型（高→低）在外圈、金鑰在內圈（0.54.0 起「高→低」以 LMArena 事實正確性為準，見 model_quality.py；
抓不到排行榜時退回下面的價格排序）：
  最高等模型 × 金鑰1 → 金鑰2 → … → 次一等模型 × 金鑰1 → …

「當下實際狀況」從三個地方來，都不寫死：
  1. 哪些模型能用：每把金鑰呼叫 GET /v1beta/models（快取 6 小時），回傳支援的功能與上下文上限 inputTokenLimit／outputTokenLimit。
  2. 等級與免費與否：官方價格頁 aistudio.google.com/docs/pricing（快取 7 天；列表出現價格頁沒有的新模型時提早重抓，一天最多一次）。
     停用日已過的模型（aistudio.google.com/docs/deprecations；請求會被轉給替代模型，用了只是重複消耗它的額度）不用。
     免費層寫「Not available」的不用；等級＝付費版輸出單價，越貴越高等（同價比版本號）。
     價格頁沒列的模型：沿用同家族（flash、flash-lite、pro…）最接近版本的單價與免費與否；新一代（主版本號比已知都大）排最前面先試。
  3. 額度：實際呼叫。429 當日額度（PerDay）→ 這把金鑰的這個模型冷卻到太平洋時間午夜；每分鐘上限 → 冷卻到 retryDelay；
     免費層 limit 0 → 冷卻 7 天；金鑰無效 → 整把冷卻 1 天；503 過載 → 等 20 秒重試一次，再失敗這次呼叫先跳過這個模型。
官方：額度以 Google Cloud 專案計算、不是以金鑰計算（「Rate limits are applied per project, not per API key」，
aistudio.google.com/docs/rate-limits，2026-12-08 查）——同一專案建多把金鑰不會多出額度，要不同專案的金鑰才有用。

指令：
  py -3 gemini_pool.py status            各用途的模型順序、每把金鑰目前哪些模型在冷卻
  py -3 gemini_pool.py refresh           立刻重抓價格頁與模型列表
  py -3 gemini_pool.py reset             清掉冷卻紀錄（確定額度已恢復時）
"""
from __future__ import annotations

import html as _html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import keypool  # noqa: E402
import model_quality  # noqa: E402

API = "https://generativelanguage.googleapis.com/v1beta"
PRICING_URL = "https://aistudio.google.com/docs/pricing"
DEPRECATIONS_URL = "https://aistudio.google.com/docs/deprecations"
MODELS_TTL = 6 * 3600      # 自己定的：模型列表一天最多變幾次，6 小時夠新
PRICING_TTL = 7 * 86400    # 自己定的：價格頁很少改；看到新模型會提早重抓
PRICING_RETRY = 86400      # 新模型觸發的提早重抓，一天最多一次
RETIRING = 30 * 86400      # 自己定的緩衝期：停用日在 30 天內的模型排最後（0.54.0；舊預覽版常比較貴，只看價格會先用快停用的）
DAY = 86400

# 不是「一般文字理解／生成」的模型（語音、即時、生圖、影片生成、音樂、嵌入、代理、機器人…）：任何用途都不選
NOT_TEXT = re.compile(r"tts|live|image|banana|embedding|transcribe|omni|lyria|genie|robotics|computer-use|\baqa\b|decision|"
                      r"deep-research|antigravity|native-audio|customtools|imagen|veo", re.I)
ALIAS = re.compile(r"-latest$")  # gemini-flash-latest 等別名指向列表裡另一個模型，不重複試
DATED = re.compile(r"-(?:preview|exp)(?:-\d{2}-\d{4}|-\d{4}-\d{2}-\d{2})?$")

# 價格頁抓不到時的最後備援（2026-12-08 從 aistudio.google.com/docs/pricing 解析；只列文字模型）。正常情況用不到。
SNAPSHOT = {
    "gemini-4-carbon": {"free": False, "out": 20.0}, "gemini-4-argon": {"free": False, "out": 20.0},
    "gemini-4-neon": {"free": False, "out": 15.0}, "gemini-4-hydrogen": {"free": True, "out": 7.5},
    "gemini-3.1-pro-preview": {"free": False, "out": 12.0},
    "gemini-3.8-flash": {"free": True, "out": 3.75}, "gemini-3.6-flash": {"free": True, "out": 3.75},
    "gemini-3-flash-preview": {"free": True, "out": 3.0}, "gemini-3.5-flash-lite": {"free": True, "out": 2.5},
    "gemini-3.1-flash-lite": {"free": True, "out": 1.5}, "gemini-2.5-flash-lite": {"free": True, "out": 0.4},
    "gemma-4": {"free": True, "out": None},
}

# 用途 → 排序方式。best：最高等優先。bulk：大量、短小的工作（例如圖中標籤，一份規格書幾十次）先用 lite 家族（每天次數多），
# 不搶 best 用途的高等模型每日額度；lite 都用完才往上用。
PROFILES = {"best": "最高等優先（整理、審稿、看影片）", "bulk": "大量短工作：flash-lite 家族優先（圖中標籤）"}


class Exhausted(Exception):
    """所有金鑰的所有候選模型都不能用（額度用完、冷卻中）。"""


# ---------- 價格頁 ----------

def page_text(raw: str) -> str:
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    s = re.sub(r"(?i)<(br|/p|/tr|/h\d|/li|/div)[^>]*>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s)
    s = re.sub(r"[ \t\xa0]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s)


_SEC = re.compile(r'^#*\s*([^\n{]+?)\s*\{% id="([a-z0-9][a-z0-9.\-]*)" %\}', re.M)
_PRICE = re.compile(r"\$\s*([0-9]+(?:\.[0-9]+)?)")


def parse_pricing(text: str) -> dict[str, dict]:
    """價格頁（Markdoc 原始碼轉成的文字）→ {模型代碼: {"free": bool|None, "out": 付費輸出單價|None}}。
    每段以 `{% id="…" %}` 開頭，段內 `[`模型代碼`]` 列出這段適用的代碼；只看 Standard 分頁的「Output price」（沒有就看 Input price）。"""
    out: dict[str, dict] = {}
    heads = list(_SEC.finditer(text))
    for i, h in enumerate(heads):
        body = text[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        codes = re.findall(r"\[`([a-z0-9][a-z0-9.\-]+)`\]", body[:800]) or [h.group(2)]
        std = body.split('{% tab title="Batch"')[0]

        def row(label: str):
            m = re.search(r"\*\s*" + label + r"[^\n]*\n\s*\*\s*([^\n]+)\n\s*\*\s*([^\n]+)", std)
            return (m.group(1).strip(), m.group(2).strip()) if m else None
        r = row("Output price") or row("Input price")
        if not r:
            continue
        free = True if "free of charge" in r[0].lower() else (False if "not available" in r[0].lower() else None)
        pm = _PRICE.search(r[1])
        for c in codes:
            out[c] = {"free": free, "out": float(pm.group(1)) if pm else None}
        if not re.findall(r"\[`", body[:800]):  # 段落沒列代碼（例如 gemma-4）：用段落 id 當家族名
            out[h.group(2)] = {"free": free, "out": float(pm.group(1)) if pm else None}
    return out


_DEP_ROW = re.compile(r"^\s*\*\s*`([a-z0-9][a-z0-9.\-]+)`\s*\n\s*\*\s*[^\n]*\n\s*\*\s*([A-Z][a-z]+ \d{1,2}, \d{4})", re.M)


def parse_deprecations(text: str) -> dict[str, float]:
    """停用頁 → {模型代碼: 停用日 epoch}。表格列：「* `代碼`」「* 發布日」「* 停用日」；停用日寫「No shutdown date announced」的不列。"""
    import datetime as _dt
    out = {}
    for m in _DEP_ROW.finditer(text):
        try:
            out[m.group(1)] = _dt.datetime.strptime(m.group(2), "%B %d, %Y").replace(tzinfo=_dt.timezone.utc).timestamp()
        except ValueError:
            continue
    return out


# ---------- 版本與家族 ----------

def version_of(code: str) -> tuple:
    m = re.match(r"(?:gemini|gemma)-(\d+)(?:\.(\d+))?", code)
    return (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)


def family_of(code: str) -> str:
    """gemini-3.8-flash → flash；gemini-3.5-flash-lite → flash-lite；gemini-4-hydrogen → hydrogen；gemma-4-31b-it → gemma。"""
    if code.startswith("gemma"):
        return "gemma"
    s = re.sub(r"^gemini-\d+(?:\.\d+)?-?", "", code)
    return DATED.sub("", s) or code


def is_preview(code: str) -> bool:
    return bool(re.search(r"-(preview|exp)\b", code))


class Catalog:
    """模型目錄：價格頁＋每把金鑰的模型列表（都有快取），與排序。"""

    def __init__(self, home: Path | None = None, http=None, now=time.time, log=print):
        self.home = home or keypool.claude_home()
        self.path = self.home / "state" / "gemini-catalog.json"
        self.http = http or _http_get
        self.now = now
        self.log = log
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    # 價格
    def pricing(self, force: bool = False, need: set[str] | None = None) -> dict:
        p = self.data.get("pricing") or {}
        age = self.now() - float(p.get("at") or 0)
        missing = need and any(not self._priced(c, p.get("models") or {}) for c in need)
        retry_ok = self.now() - float(p.get("tried") or 0) > PRICING_RETRY
        if force or ((age > PRICING_TTL or missing) and retry_ok):  # 抓失敗後一天內不重抓（用舊資料或內建備援）
            try:
                models = parse_pricing(page_text(self.http(PRICING_URL, {})))
                if len(models) < 5:
                    raise ValueError(f"只解析出 {len(models)} 個模型，頁面格式可能改了")
                try:
                    dep = parse_deprecations(page_text(self.http(DEPRECATIONS_URL, {})))
                except Exception:  # noqa: BLE001  停用頁抓不到不影響排序：停用的模型呼叫時回 404 也會被記下
                    dep = p.get("deprecated") or {}
                p = {"at": self.now(), "tried": self.now(), "models": models, "deprecated": dep}
            except Exception as e:  # noqa: BLE001
                self.log(f"〔Gemini 價格頁抓取失敗（{type(e).__name__}: {str(e)[:80]}），沿用{'上次的資料' if p.get('models') else '內建備援資料（2026-12-08）'}〕")
                p = {**p, "tried": self.now()}
            self.data["pricing"] = p
            self._save()
        return p.get("models") or SNAPSHOT

    @staticmethod
    def _priced(code: str, prices: dict) -> bool:
        return code in prices or family_of(code) == "gemma"

    # 模型列表
    def models(self, key: str, force: bool = False) -> list[dict]:
        fp = keypool.fingerprint(key)
        ent = (self.data.get("models") or {}).get(fp) or {}
        if not force and self.now() - float(ent.get("at") or 0) < MODELS_TTL and ent.get("list"):
            return ent["list"]
        lst, token = [], ""
        try:
            for _ in range(10):
                q = "pageSize=1000" + (f"&pageToken={token}" if token else "")
                d = json.loads(self.http(f"{API}/models?{q}", {"x-goog-api-key": key}))
                for m in d.get("models") or []:
                    lst.append({"name": str(m.get("name", "")).removeprefix("models/"),
                                "in": int(m.get("inputTokenLimit") or 0), "out": int(m.get("outputTokenLimit") or 0),
                                "methods": list(m.get("supportedGenerationMethods") or [])})
                token = d.get("nextPageToken") or ""
                if not token:
                    break
        except Exception as e:  # noqa: BLE001
            if ent.get("list"):
                return ent["list"]  # 暫時連不上：用舊的
            raise RuntimeError(f"列不出模型（{type(e).__name__}: {str(e)[:120]}）") from None
        self.data.setdefault("models", {})[fp] = {"at": self.now(), "list": lst}
        self._save()
        return lst

    # 排序
    @staticmethod
    def text_models(lst: list[dict]) -> list[dict]:
        names = {m["name"] for m in lst}
        out = []
        for m in lst:
            n = m["name"]
            if "generateContent" not in m["methods"] or NOT_TEXT.search(n) or ALIAS.search(n):
                continue
            if DATED.search(n) and DATED.sub("", n) in names:  # 同一模型的預覽版／日期版，正式版在就不用
                continue
            out.append(m)
        return out

    @staticmethod
    def score(code: str, prices: dict, known_major: int) -> tuple[bool | None, float]:
        """(免費與否, 等級分數＝付費輸出單價)。價格頁沒有的：沿用同家族最接近版本；新一代排最前。"""
        if code in prices:
            p = prices[code]
            return p.get("free"), float(p.get("out") or 0.01)
        fam, ver = family_of(code), version_of(code)
        if fam == "gemma":
            g = next((v for k, v in prices.items() if k.startswith("gemma")), {"free": True})
            size = re.search(r"-(\d+)b\b", code)
            return g.get("free", True), 0.01 + (int(size.group(1)) if size else 0) / 1e5  # 開放權重模型：最後的備援，大的先
        if ver[0] > known_major:
            return None, 1e6 + ver[0] * 100 + ver[1]  # 價格頁還沒列的新一代：先試，不是免費的話第一次呼叫就會知道
        same = [(abs((version_of(k)[0] - ver[0]) * 100 + version_of(k)[1] - ver[1]), k) for k in prices
                if family_of(k) == fam and k.startswith("gemini")]
        if same:
            p = prices[min(same)[1]]
            return p.get("free"), float(p.get("out") or 0.01)
        return None, 0.05  # 完全不認識的家族：排在已知模型後面

    def deprecated(self) -> dict[str, float]:
        return (self.data.get("pricing") or {}).get("deprecated") or {}

    def rank(self, lst: list[dict], prices: dict, profile: str = "best", need_tokens: int = 0,
             deprecated: dict | None = None) -> list[dict]:
        known_major = max((version_of(k)[0] for k in prices if k.startswith("gemini")), default=0)
        dep = self.deprecated() if deprecated is None else deprecated
        rows = []
        for m in self.text_models(lst):
            if need_tokens and m["in"] and need_tokens > m["in"]:
                continue  # 上下文裝不下
            if dep.get(m["name"], float("inf")) <= self.now():
                continue  # 已過停用日（請求會被轉給替代模型）
            free, sc = self.score(m["name"], prices, known_major)
            if free is False:
                continue  # 免費層不能用
            retiring = dep.get(m["name"], float("inf")) - self.now() <= RETIRING  # 30 天內就停用：還能用，但排最後
            rows.append(({**m, "score": sc, "free": free, "est": m["name"] not in prices}, (retiring, -sc, tuple(-x for x in version_of(m["name"])), is_preview(m["name"]), m["name"])))
        rows.sort(key=lambda r: r[1])
        out = [r[0] for r in rows]
        if profile == "bulk":
            out = [m for m in out if family_of(m["name"]).endswith("lite")] + [m for m in out if not family_of(m["name"]).endswith("lite")]
        return out


def _http_get(url: str, headers: dict, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (cds-gemini-pool)", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _http_post(url: str, body: dict, headers: dict, timeout: int) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


# ---------- 錯誤分類 ----------

def classify(code: int, msg: str, now: float) -> tuple[str, float, str]:
    """HTTP 錯誤 → (範圍 key／model／skip／retry, 冷卻到期 epoch, 說明)。純函式，有測試。
    範圍：model＝這把金鑰的這個模型；key＝整把金鑰；skip＝這次呼叫先跳過這個模型（不記）；retry＝伺服器忙，可重試。"""
    low = msg.lower()
    if code == 429:
        if re.search(r"limit:\s*0\b|\"quotaValue\":\s*\"0\"", msg):
            return "model", now + 7 * DAY, "免費方案不能用這個模型（limit 0）"
        if "perday" in low or "per day" in low or "daily" in low:
            return "model", keypool.next_pacific_midnight(now), "當日額度用完（太平洋時間午夜重置）"
        m = re.search(r"\"retryDelay\":\s*\"(\d+(?:\.\d+)?)s\"", msg)
        wait = float(m.group(1)) if m else 60.0
        if "perminute" in low or "per minute" in low or m:
            return "model", now + max(wait, 5.0), f"每分鐘上限（{int(wait)} 秒後可再用）"
        return "model", now + 15 * 60, "限流（429）"
    if code in (500, 502, 503, 504):
        return "retry", 0.0, f"伺服器忙（{code}）"
    if code in (401,) or "api_key_invalid" in low or "api key not valid" in low or "api key expired" in low:
        return "key", now + DAY, "金鑰無效或過期"
    if code in (403, 404):
        return "model", now + DAY, "這把金鑰不能用這個模型" + ("（找不到）" if code == 404 else "（沒有權限）")
    return "skip", 0.0, f"HTTP {code}"


class Pool:
    """build(model, key, max_output) → generateContent 的 body。generate() 依「模型高→低 × 金鑰 1→N」試，回 (文字, 模型, 金鑰標籤)。"""

    def __init__(self, keys: list[str] | None = None, home: Path | None = None, log=print, http_get=None, http_post=None,
                 sleep=time.sleep, now=time.time, quality=None):
        self.keys = keys if keys is not None else keypool.load_keys("gemini", "GEMINI_API_KEY", home)
        # 跨廠商品質分數（model_quality，LMArena 事實正確性）：同一用途內照它排；測試（有給 http_get）不自動連網
        self.quality = quality if quality is not None else (model_quality.Quality(home, now=now, log=log) if http_get is None else None)
        self.log = log
        self.cat = Catalog(home, http_get, now, log)
        self.cd = keypool.Cooldown("gemini", home, now)
        self.post = http_post or _http_post
        self.sleep = sleep
        self.now = now
        self.busy: dict[str, float] = {}  # 模型 → 這個程序內暫時跳過到幾點（503 過載不分金鑰）
        self.budget = keypool.TestBudget("gemini", home, now)  # CDS_KEY_TEST=1 時：每把金鑰每個模型最多用額度的 20%

    def plan(self, profile: str = "best", need_tokens: int = 0, models: list[str] | None = None) -> list[tuple[str, list[str]]]:
        """[(模型, [可用這個模型的金鑰…])]，依等級高→低。models：使用者指定的順序（只換金鑰、不自動排序）。"""
        per_key: dict[str, list[dict]] = {}
        for k in self.keys:
            if self.cd.until(k) > self.now():
                continue  # 整把金鑰冷卻中，連列表都不用叫
            try:
                per_key[k] = self.cat.models(k)
            except RuntimeError as e:
                self.log(f"〔Gemini {keypool.key_label(self.keys, k)}：{e}〕")
        allm: dict[str, dict] = {}
        for lst in per_key.values():
            for m in lst:
                allm.setdefault(m["name"], m)
        if models:
            order = [n for n in models if n in allm] + [n for n in models if n not in allm and not per_key]
            limits = {n: allm.get(n, {}) for n in order}
        else:
            prices = self.cat.pricing(need={m["name"] for m in Catalog.text_models(list(allm.values()))})
            ranked = self.cat.rank(list(allm.values()), prices, profile, need_tokens)
            order = self._by_quality([m["name"] for m in ranked], profile)
            limits = {m["name"]: m for m in ranked}
        plan = []
        for n in order:
            ks = [k for k in self.keys if (not per_key or k not in per_key) or any(m["name"] == n for m in per_key[k])]
            if ks:
                plan.append((n, ks))
        self._limits = limits
        return plan

    def _by_quality(self, order: list[str], profile: str) -> list[str]:
        """同一用途內照事實正確性排（0.54.0；使用者：「不同家的每個模型你也要去看哪個回答品質最好、最精準」）。
        bulk 仍是 lite 家族在前（每天次數多），各自照分數排。分數表抓不到就維持價格排序。"""
        if self.quality is None:
            return order
        try:
            self.quality.table()
        except Exception:  # noqa: BLE001
            return order
        if profile == "bulk":
            lite = [n for n in order if family_of(n).endswith("lite")]
            return self.quality.sort(lite) + self.quality.sort([n for n in order if n not in lite])
        return self.quality.sort(order)

    def generate(self, build, profile: str = "best", need_tokens: int = 0, models: list[str] | None = None,
                 timeout: int = 600, max_wait: float = 90.0) -> tuple[str, str, str]:
        if not self.keys:
            raise Exhausted("沒有 Gemini 金鑰（設定視窗或 `install.py web --key gemini=…`；可填多把）")
        plan = self.plan(profile, need_tokens, models)
        if not plan:
            raise Exhausted(f"指定的模型 {'、'.join(models)} 不在這些金鑰的模型列表（`gemini_pool.py status` 看可用的）" if models
                            else "沒有可用的模型（金鑰都無效、列不出模型，或上下文都裝不下）")
        for _round in range(4):
            for model, keys in plan:
                if self.busy.get(model, 0) > self.now():
                    continue
                for k in keys:
                    if self.cd.until(k, model):
                        continue
                    if keypool.test_mode() and not self.budget.allow(k, model):
                        continue  # 測試已用到這把金鑰這個模型額度的 20%：留給正式使用
                    if keypool.test_mode():
                        self.budget.spend(k, model)
                    r = self._try(model, k, build, timeout)
                    if r is not None:
                        return r
                    if self.busy.get(model, 0) > self.now():
                        break  # 這個模型過載或這次的內容不適合它：換下一個模型，不換金鑰
            # 都不能用：最早恢復的組合若在 max_wait 內（每分鐘上限），等它再試一輪；當日額度用完就不等
            ups = [self.cd.until(k, m) for m, ks in plan if self.busy.get(m, 0) <= self.now() for k in ks]
            soonest = min((u for u in ups if u), default=None)
            if soonest is not None and soonest - self.now() <= max_wait:
                w = max(1.0, soonest - self.now())
                self.log(f"〔Gemini 全部在每分鐘上限，等 {int(w)} 秒〕")
                self.sleep(w)
                continue
            break
        if keypool.test_mode():
            raise Exhausted("測試模式（CDS_KEY_TEST=1）：每把金鑰各模型的測試額度（20%）已用完或都在冷卻；正式使用不受影響")
        raise Exhausted("所有金鑰的候選模型都在冷卻（多半是當日額度用完；`gemini_pool.py status` 看細節）")

    def _try(self, model: str, key: str, build, timeout: int):
        lab = keypool.key_label(self.keys, key)
        out_lim = int((getattr(self, "_limits", {}).get(model) or {}).get("out") or 0)
        for attempt in range(2):
            try:
                data = self.post(f"{API}/models/{model}:generateContent", build(model, key, out_lim), {"x-goog-api-key": key}, timeout)
                cand = (data.get("candidates") or [{}])[0]
                if cand.get("finishReason") not in ("STOP", None):
                    raise RuntimeError(f"finishReason={cand.get('finishReason')}")
                text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts") or [] if not p.get("thought")).strip()
                if not text:
                    raise RuntimeError("回應沒有文字")
                return text, model, lab
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", "replace")
                scope, until, why = classify(e.code, msg, self.now())
                qv = re.search(r"\"quotaValue\":\s*\"(\d+)\"", msg)
                if e.code == 429 and qv and int(qv.group(1)) > 0 and "當日" in why:
                    self.budget.learn(model, int(qv.group(1)), "day")  # 記下真實的每日上限，測試額度（20%）以它為準
                if scope == "retry" and attempt == 0:
                    self.log(f"〔Gemini {model} {lab}：{why}，20 秒後重試〕")
                    self.sleep(20)
                    continue
                if scope == "retry" or scope == "skip":
                    self.log(f"〔Gemini {model} {lab}：{why}，這次先換下一個模型：{msg[:100]}〕")
                    self.busy[model] = self.now() + 600
                    return None
                self.cd.mark(key, "*" if scope == "key" else model, until, why)
                self.log(f"〔Gemini {model} {lab}：{why}，換下一把{'金鑰' if scope == 'key' else '金鑰／模型'}〕")
                return None
            except Exception as e:  # noqa: BLE001  逾時、輸出被截斷：跟內容有關，換模型
                self.log(f"〔Gemini {model} {lab}：{type(e).__name__}: {str(e)[:100]}，換下一個模型〕")
                self.busy[model] = self.now() + 600
                return None
        return None


def text_body(prompt: str, temperature: float = 0.2, max_output: int = 65536):
    """常用的 build：純文字提示詞。max_output 會再被模型的 outputTokenLimit 壓下來。"""
    def build(model: str, key: str, out_lim: int) -> dict:
        n = min(max_output, out_lim) if out_lim else max_output
        return {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": temperature, "maxOutputTokens": n}}
    return build


def estimate_tokens(text: str) -> int:
    """粗估 token：中日韓字元每字 1、其餘每 4 字元 1（只用來排除上下文明顯裝不下的模型）。"""
    cjk = len(re.findall(r"[　-鿿가-힯]", text))
    return cjk + (len(text) - cjk) // 4


# ---------- 指令 ----------

def _fmt(t: float) -> str:
    return time.strftime("%m-%d %H:%M", time.localtime(t))


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "status"
    pool = Pool()
    if cmd == "reset":
        print(f"已清掉 {pool.cd.clear()} 筆 Gemini 冷卻紀錄")
        return 0
    if not pool.keys:
        print("沒有 Gemini 金鑰（設定視窗或 `install.py web --key gemini=…`）")
        return 2
    if cmd == "refresh":
        pool.cat.pricing(force=True)
        for k in pool.keys:
            try:
                pool.cat.models(k, force=True)
            except RuntimeError as e:
                print(f"{keypool.key_label(pool.keys, k)}：{e}")
        print("已重抓價格頁與模型列表")
    elif cmd != "status":
        print(__doc__)
        return 2
    print(f"金鑰 {len(pool.keys)} 把（額度以 Google Cloud 專案計算：同一專案的多把金鑰共用額度）")
    for prof, desc in PROFILES.items():
        plan = pool.plan(prof)
        print(f"\n【{prof}】{desc}")
        for i, (m, ks) in enumerate(plan, 1):
            info = pool._limits.get(m) or {}
            cold = [f"{keypool.key_label(pool.keys, k)} 冷卻到 {_fmt(pool.cd.until(k, m))}（{pool.cd.why(k, m)}）" for k in ks if pool.cd.until(k, m)]
            sc = info.get("score")
            tier = ("新一代，價格頁未列，先試" if sc and sc >= 1e6 else
                    (f"價格頁未列，比照同家族 ${sc:g}/M" if info.get("est") else f"付費輸出 ${sc:g}/M") if sc and sc > 0.05 else "價格頁未列，排最後")
            print(f"{i:>2}. {m}（{tier}；上下文 {info.get('in', 0):,}）" + ("　" + "；".join(cold) if cold else ""))
    p = pool.cat.data.get("pricing") or {}
    print(f"\n價格頁資料：{_fmt(float(p['at'])) if p.get('at') else '內建備援'}；模型列表每 6 小時更新")
    return 0


if __name__ == "__main__":
    sys.exit(main())
