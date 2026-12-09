#!/usr/bin/env python3
"""跨廠商模型品質分數（0.54.0）。只用標準庫。gemini_pool 用它排 Gemini；各專案要比較不同家的模型時也用它（或照同一套規則自己實作）。

使用者需求（2026-12-09）：「不同家的每個模型你也要去看哪個回答品質最好、最精準，全部一起比較」
「各項功能都要用適合的模型，然後優先使用該類型模型的最高等」。

資料：LMArena 排行榜（Hugging Face 資料集 lmarena-ai/leaderboard-dataset，CC-BY-4.0，不用金鑰），
經 datasets-server 的 filter API 取「latest」分割、category＝overall 的列。快取一天（state/model-quality.json）。
- 文字：text_factuality（事實正確性）與 text（整體品質）兩榜平均（0.54.1）；text 先用兩邊都有的模型算分差中位數換算到事實正確性的尺度。
  只上了一榜的模型用那一榜的分數。
- 看圖：vision；沒有看圖分數的用文字分數換算（同樣用分差中位數）。
- 分數取信賴區間下緣（rating_lower，票數少的不會一時衝前面）；同一模型多個思考等級版本取最高。
- 排序：分數高→低；沒有分數的（排行榜還沒列的新模型）留在原本順序裡「排在它後面的第一個有分數模型」的前面，
  所以原本把新一代排最前的清單，新一代仍先試；後面都沒有有分數的就放最後。
同一套規則的 TypeScript 版在 AI-Search-Fetch 的 src/router/modelQuality.ts。

指令：
  py -3 model_quality.py status [模型 id …]   分數表日期與各模型分數（沒給 id 列前 20 名）
  py -3 model_quality.py refresh               立刻重抓
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import keypool  # noqa: E402

DATASET = "lmarena-ai/leaderboard-dataset"
FILTER = "https://datasets-server.huggingface.co/filter"
PAGE = 100
MAX_PAGES = 8
TTL = 86400  # 自己定的：排行榜大約每週更新，一天抓一次夠新
CONFIGS = ("text_factuality", "text", "vision")
# 只當最後備援、不照分數往前排（0.54.1）：Gemini API 上的 Gemma（開放權重）。2026-12-09 實測 gemma-4-31b-it 分數與 3.5 Flash-Lite
# 幾乎一樣，但一次要 46 秒、把推理過程寫進輸出、沒照 JSON 格式回；gemini_pool 原本也把它列為「最後的備援」
LAST_RESORT = re.compile(r"^gemma-")


def norm_model(name: str) -> str:
    """名稱正規化（排行榜名稱與各家 API 的模型 id 都用這個）：小寫、去括號註記、去廠商前綴與部署後綴、空白換成 -。"""
    s = re.sub(r"\([^)]*\)", " ", name.lower()).strip()
    s = re.sub(r"^@cf/", "", s)
    s = re.sub(r"^[a-z0-9_.-]+/", "", s)
    s = re.sub(r":free$", "", s)
    s = re.sub(r"-+", "-", re.sub(r"\s+", "-", s))
    s = re.sub(r"-(fp8-fast|fp8|awq|int8)$", "", s)
    s = re.sub(r"-it$", "", s)
    return s.strip("-")


def loose_key(n: str) -> str:
    """再寬鬆一點的鍵：去掉 -preview／-exp 與日期版號、-instruct（排行榜常只列預覽版或只列正式版）。"""
    n = re.sub(r"-(preview|exp)(-\d{2}-\d{4}|-\d{4}-\d{2}-\d{2}|-\d{2}-\d{2})?", "", n)
    return re.sub(r"-instruct$", "", n)


def to_row(r: dict | None) -> dict | None:
    if not r or not isinstance(r.get("model_name"), str):
        return None
    try:
        rating = float(r["rating"])
    except (KeyError, TypeError, ValueError):
        return None
    lower = r.get("rating_lower")
    return {"name": r["model_name"], "lower": float(lower) if isinstance(lower, (int, float)) else rating,
            "date": str(r.get("leaderboard_publish_date") or "")}


def _best(rows: list[dict]) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in rows:
        k = norm_model(r["name"])
        if k not in out or r["lower"] > out[k]:
            out[k] = r["lower"]
    return out


def _with_loose(m: dict[str, float]) -> dict[str, float]:
    out = dict(m)
    for k, v in m.items():
        lk = loose_key(k)
        if lk not in m and (lk not in out or v > out[lk]):
            out[lk] = v
    return out


def _median(xs: list[float]) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def build(fact: list[dict], text: list[dict], vision: list[dict], now: float) -> dict:
    """三個子集 → 分數表（純函式，有測試）。算分差只用正式名，寬鬆名只用來查詢（否則同一模型會被算兩次）。"""
    f, t = _best(fact), _best(text)
    off = _median([f[k] - t[k] for k in f if k in t])
    # 兩榜都有的取平均（0.54.1）：只看事實正確性時 3.5 Flash 排在 3.8 前面，但兩者事實正確性只差 9 分、信賴區間重疊，
    # 整體品質 3.8 卻明確領先 18 分；使用者要的是「回答品質最好、最精準」兩者
    merged = {}
    for k in set(f) | set(t):
        a, b = f.get(k), (t[k] + off if k in t else None)
        merged[k] = (a + b) / 2 if a is not None and b is not None else (a if a is not None else b)
    v = _best(vision)
    voff = _median([v[k] - merged[k] for k in v if k in merged])
    vis = dict(v)
    if v:
        for k, x in merged.items():
            vis.setdefault(k, x + voff)
    date = max((r["date"] for r in fact + text + vision), default="")
    return {"at": now, "date": date, "text": _with_loose(merged), "vision": _with_loose(vis)}


def _get_json(url: str, timeout: int = 60) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (cds-model-quality)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def fetch(config: str, get=_get_json) -> list[dict]:
    """一個子集的 overall 排名（分頁取完；HF 的篩選 API 偶爾逾時，每頁重試一次）。"""
    out: list[dict] = []
    where = urllib.parse.quote("\"category\"='overall'")
    for page in range(MAX_PAGES):
        url = f"{FILTER}?dataset={urllib.parse.quote(DATASET)}&config={config}&split=latest&where={where}&offset={page * PAGE}&length={PAGE}"
        try:
            d = get(url)
        except Exception:  # noqa: BLE001
            d = get(url)
        rows = [x for x in (to_row(r.get("row")) for r in d.get("rows") or []) if x]
        out += rows
        total = d.get("num_rows_total")
        if len(rows) < PAGE or (isinstance(total, int) and len(out) >= total):
            break
    return out


class Quality:
    """分數表（快取一天）。抓不到就用舊的；某個子集這次沒抓到，那部分沿用上次的分數。"""

    def __init__(self, home: Path | None = None, get=_get_json, now=time.time, log=print):
        self.path = (home or keypool.claude_home()) / "state" / "model-quality.json"
        self.get, self.now, self.log = get, now, log
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def table(self, force: bool = False) -> dict:
        age = self.now() - float(self.data.get("at") or 0)
        tried = self.now() - float(self.data.get("tried") or 0)
        if force or (age > TTL and tried > 3600):
            self.refresh()
        return self.data

    def refresh(self) -> dict:
        got: dict[str, list[dict]] = {}
        for c in CONFIGS:
            try:
                got[c] = fetch(c, self.get)
            except Exception as e:  # noqa: BLE001
                self.log(f"〔LMArena {c} 抓取失敗（{type(e).__name__}），沿用上次的分數〕")
                got[c] = []
        if len(got["text_factuality"]) < 10:
            self.data["tried"] = self.now()
            self._save()
            return self.data
        new = build(got["text_factuality"], got["text"], got["vision"], self.now())
        for kind in ("text", "vision"):
            for k, v in (self.data.get(kind) or {}).items():
                new[kind].setdefault(k, v)
        new["tried"] = self.now()
        self.data = new
        self._save()
        return self.data

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def of(self, model: str, kind: str = "text") -> float | None:
        t = (self.data.get(kind) or {})
        n = norm_model(model)
        return t.get(n, t.get(loose_key(n)))

    def sort(self, items: list, key=lambda x: x, kind: str = "text") -> list:
        """分數高→低（穩定）；沒有分數的留在原本排在它後面的第一個有分數模型前面，後面沒有就放最後。"""
        if not (self.data.get(kind) or {}):
            return list(items)
        raw = [self.of(key(x), kind) for x in items]
        eff = []
        for i, s in enumerate(raw):
            if s is not None:
                eff.append(s)
                continue
            nxt = next((v for v in raw[i + 1:] if v is not None), None)
            eff.append(float("-inf") if nxt is None else nxt + 0.001)
        last = [bool(LAST_RESORT.match(norm_model(key(x)))) for x in items]
        order = sorted(range(len(items)), key=lambda i: (last[i], -eff[i], i))
        return [items[i] for i in order]


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    q = Quality()
    if argv[:1] == ["refresh"]:
        q.refresh()
        argv = argv[1:]
    elif argv[:1] == ["status"]:
        argv = argv[1:]
    d = q.table()
    print(f"LMArena 事實正確性＋整體品質兩榜平均（排行榜 {d.get('date') or '未取得'}；資料 CC-BY-4.0，lmarena.ai）")
    if argv:
        for m in argv:
            s, v = q.of(m), q.of(m, "vision")
            print(f"  {m}：文字 {s:.0f}" if s is not None else f"  {m}：文字 無分數", end="")
            print(f"、看圖 {v:.0f}" if v is not None else "")
    else:
        for k, s in sorted((d.get("text") or {}).items(), key=lambda kv: -kv[1])[:20]:
            print(f"  {s:.0f}  {k}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
