"""doctrans 共用：文件設定（doctrans.json）、Gemini 呼叫、分段。所有子模組只從這裡拿，不各自重寫。

設定檔放在每份文件的工作資料夾（init 產生），可手改：
  pdf、title（型號）、subtitle、doc_id、copyright、product（給提示詞的產品說明）、regions（分段）、
  models（deep／table／review 各自的模型順序）、fig_fixes（圖中術語人工修正）、content_width（原書內文寬 pt）
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"

# 2026-12-04 實測（KSZ8863 規格書）：免費方案 gemini-4-hydrogen 品質最好（每天 20 次），3.8/3.6 Flash 每天 20 次常 503，
# 3.5/3.1 Flash-Lite 每天 500 次當大量備援。深度整理優先 Hydrogen。
DEFAULT_MODELS = {
    "deep": ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"],
    "table": ["gemini-4-hydrogen", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
    "review": ["gemini-4-hydrogen", "gemini-3.1-flash-lite", "gemini-3.5-flash-lite"],
    "figure": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
}
TABLE_HINT = re.compile(r"REGISTER|ELECTRICAL|TIMING|PACKAGE|OPERATING|CHARACTERISTIC|RATINGS|APPENDIX|PRODUCT IDENT", re.I)
CHAPTER = re.compile(r"^(\d+)\.0\s+([A-Z][A-Z0-9 ,/&()\-]+)$")


class Doc:
    """一份文件的工作資料夾。"""

    def __init__(self, root: str | Path = "."):
        self.root = Path(root).resolve()
        self.cfg_path = self.root / "doctrans.json"
        if not self.cfg_path.is_file():
            raise SystemExit(f"找不到 {self.cfg_path}；先跑 `doctrans.py init <PDF>`")
        self.cfg = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        self.src = self.root / "source" / "source_en.md"
        self.chunks = self.root / "chunks"
        self.figs = self.root / "figs"
        self.chunks.mkdir(exist_ok=True)

    @property
    def pdf(self) -> Path:
        return Path(self.cfg["pdf"])

    def models(self, kind: str) -> list[str]:
        return (self.cfg.get("models") or {}).get(kind) or DEFAULT_MODELS[kind]

    def build_chunks(self) -> list[dict]:
        """依 regions 切段；每段超過上限就在小節標題處切開。"""
        lines = self.src.read_text(encoding="utf-8").splitlines()
        noise = re.compile(self.cfg.get("noise_regex") or r"^(\?|©)\s*20\d\d.*page \d+\s*$")
        title = self.cfg.get("title", "")
        head = re.compile(r"^(\d+\.\d+(\.\d+)*|\d+\.0|TABLE \d+-\d+|FIGURE \d+-\d+)\s", re.I)
        out = []
        for r in self.cfg["regions"]:
            seg = [l for l in lines[r["start"] - 1:min(r["end"], len(lines))] if not noise.match(l.strip()) and l.strip() != title]
            lim = 14000 if r["kind"] == "deep" else 22000
            buf, size, part = [], 0, 1
            for l in seg:
                if buf and size > lim and (head.match(l) or not l.strip() or size > lim * 1.4):
                    out.append({"region": r["name"], "kind": r["kind"], "part": part, "text": "\n".join(buf)})
                    buf, size, part = [], 0, part + 1
                buf.append(l)
                size += len(l) + 1
            if buf:
                out.append({"region": r["name"], "kind": r["kind"], "part": part, "text": "\n".join(buf)})
        for i, c in enumerate(out, 1):
            c["id"] = f"{i:03d}"
        return out


def auto_regions(src_lines: list[str]) -> list[dict]:
    """依「N.0 標題」章節自動分區；表格為主的章（暫存器、電氣特性、時序、封裝、附錄）用 table，其餘 deep。
    第一個章節之前（封面特色、目錄）另成一區 deep。目錄行（含 ....）不算章節。"""
    heads = [(i + 1, m.group(1), m.group(2).strip()) for i, l in enumerate(src_lines)
             if (m := CHAPTER.match(l.strip())) and "...." not in l]
    regions = []
    if heads and heads[0][0] > 1:
        regions.append({"start": 1, "end": heads[0][0] - 1, "name": "封面特色與目錄", "kind": "deep"})
    for k, (ln, num, t) in enumerate(heads):
        end = heads[k + 1][0] - 1 if k + 1 < len(heads) else 999999
        regions.append({"start": ln, "end": end, "name": f"第 {num} 章 {t.title()}", "kind": "table" if TABLE_HINT.search(t) else "deep"})
    return regions


def load_key() -> str:
    """Gemini 金鑰：環境變數 GEMINI_API_KEY 優先，否則 <CLAUDE_HOME>/claude-dev-system/config/local.json 的 keys.gemini。"""
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    p = home / "claude-dev-system" / "config" / "local.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))["keys"]["gemini"]
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"找不到 Gemini 金鑰（GEMINI_API_KEY 或 {p} 的 keys.gemini）：{e}")


def call(model: str, key: str, prompt: str, timeout: int = 600) -> str:
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 65536}}
    req = urllib.request.Request(API.format(m=model), json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    cand = data["candidates"][0]
    if cand.get("finishReason") not in ("STOP", None):
        raise RuntimeError(f"finishReason={cand.get('finishReason')}")
    return "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought")).strip()


def call_chain(models: list[str], key: str, prompt: str, dead: set[str], log=print) -> tuple[str, str] | None:
    """依序試模型：503 忙碌重試一次就換下一個；429 當日額度用完記進 dead；全部失敗回 None。"""
    for m in models:
        if m in dead:
            continue
        for attempt in range(2):
            try:
                return call(m, key, prompt), m
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", "replace")[:160]
                if e.code == 429:
                    log(f"[額度] {m} 429，換下一個模型：{msg[:80]}")
                    dead.add(m)
                    break
                if e.code in (500, 503, 504) and attempt == 0:
                    time.sleep(20)
                    continue
                log(f"[錯誤] {m} HTTP {e.code}：{msg[:80]}")
                break
            except Exception as e:  # noqa: BLE001  逾時、輸出被截斷
                log(f"[錯誤] {m} {type(e).__name__}: {str(e)[:100]}")
                break
    return None
