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
TABLE_HINT = re.compile(r"REGISTER|ELECTRICAL|TIMING|PACKAG|OPERATING|CHARACTERISTIC|RATINGS|APPENDIX|PRODUCT IDENT|SPECIFICATION|"
                        r"MECHANICAL|ORDER|REVISION|MEMORY MAP", re.I)
# 圖表編號：Microchip「3-1」、TI「7-1」、ST／ADI／NXP「12」。
# 圖說：「FIGURE 3-1:」「Figure 7-1.」「Figure 12.」、NXP「Fig 1.」；表名：「TABLE 3-1:」「Table 6-1.」「Table 5.」
FIG_ID = r"\d+(?:-\d+)?"
# 圖號後面要接「. :」，或換行且下一行是標題（Infineon「Figure 2」與標題分兩行、沒有標點）；
# Renesas「Figure 1 - 1 Part Number…」號碼中間有空白、後面只有一個空白（用時要去掉空白：cap_id）。
# 不算圖說（2026-12-07 實測）：內文「Figure 7-1 shows…」；左右對齊的內文有兩個空白（KSZ「Figure 8-1  shows」），不能用空白數判斷；
# ADI 雙欄內文換行後單獨一行的交互參照「Figure 5」「Figure 5↵Figure 7」（下一行沒有標題或又是 Figure）。
_CAP_NUM = (r"(\d+ - \d+(?= )|" + FIG_ID + r"(?=\s*[.:]|[ \t]*\n(?!\s*(?:FIGURE|Figure|Fig\b|TABLE|Table))\s*\S))"
            r"\s*[.:]?\s*(.*)")
CAP_FIG = re.compile(r"^(?:FIGURE|Figure|Fig\.?)\s+" + _CAP_NUM, re.S)
CAP_TAB = re.compile(r"^(?:TABLE|Table)\s+" + _CAP_NUM, re.S)


def cap_id(s: str) -> str:
    return re.sub(r"\s+", "", s)
DOT_LEADER = re.compile(r"\.\s?\.\s?\.")  # 目錄行的點線
# 章：Microchip「3.0 FUNCTIONAL DESCRIPTION」、TI「6 Specifications」、ST「5  Electrical characteristics」、NXP「1. General description」
# ADI 的章沒有編號（「SPECIFICATIONS」），靠 PDF 書籤（outline_heads）
CHAPTER = re.compile(r"^(\d{1,2})(\.0|\.)?\s+([A-Z][A-Za-z][^|]{1,70})$")
# 各廠牌頁首頁尾（另有 detect_noise 依重複次數自動找）
NOISE_DEFAULT = (r"^(\?|©)\s*20\d\d.*page \d+\s*$|^(Product Folder Links|Submit Document Feedback)\b|^www\.\w+\.com\b|"
                 r"^Copyright ©|\b(DS|DocID)\d+ Rev \d+|^\d+/\d+$|^DS\d+[A-Z]?-page \d+|"
                 r"Rev\. ?\w+ \| Page \d+ of \d+|\bRev\. \d+ — .*\b\d+ of \d+$|subject to legal disclaimers|^© NXP|"
                 # Infineon「Data Sheet 7 Revision 1.2, 2019-12-20」、Renesas「R01DS0244EJ0241 Rev. 2.41 Page 36 of 103」、Intersil「FN8424.2」
                 r"^Data ?Sheet \d+ Revision [\d.]+|\bR\d{2}DS\d{4}EJ\d{4}\b|^Page \d+ of \d+$|^FN\d{4}\.\d+$|"
                 # onsemi 每頁頁尾「www.onsemi.com Share Feedback」「3 Your Opinion Matters」
                 r"\bYour Opinion Matters$|^Share Feedback\b|"
                 # Atmel 每頁頁尾「ATtiny25/45/85 [DATASHEET] 21」「2 AT24C256C [DATASHEET]」（頁碼每頁不同，重複次數抓不到）
                 r"^(\d+\s+)?\S+ \[DATASHEET\](\s+(\d+|[ivxl]+))?$")  # 目錄頁是羅馬數字頁碼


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

    def is_noise(self, line: str) -> bool:
        s = line.strip()
        if s.startswith("|"):  # markitdown 常把頁首頁尾併成表格的一列（Infineon、Renesas、Intersil）→ 只看有字的格
            s = " ".join(c.strip() for c in s.strip("|").split("|") if c.strip())
        return bool(s) and (s in set(self.cfg.get("noise_lines") or []) or s == self.cfg.get("title")
                            or re.search(self.cfg.get("noise_regex") or NOISE_DEFAULT, s) is not None)

    def source_lines(self) -> list[str]:
        """原文各行；沒有圖說的圖（Renesas 時序圖）在它的標題行後面插入 [[FIG P36-1]] 標記，譯文才放得回原位。"""
        lines = self.src.read_text(encoding="utf-8").splitlines()
        fj = self.figs / "figs.json"
        if not fj.exists():
            return lines
        figs = [f for f in json.loads(fj.read_text(encoding="utf-8")) if f.get("uncaptioned") and f.get("title")]
        pos, extra = 0, {}
        # 只比英數字：PDF 把上下標拆開（「I 2 C」對原文「I2C」）、項目符號「•20-pin」少空白；
        # 標題常被 markitdown 放進表格列（「| 3.1 | 20-pin package |」）→ 先攤平（2026-12-07 RL78 53 張只對到 30 張）
        def key(s: str) -> str:
            return re.sub(r"[^a-z0-9]", "", s.lower())
        keys = [key(l) for l in lines]
        for f in figs:  # 依頁序；同名標題（「Simplified SPI … diagram」出現 8 次）依序對下一個
            t = key(f["title"])
            # 兩行的標題（「Simplified SPI … diagram」＋「(Slave Transmission …)」）轉文字後分兩行 → 對第一行
            hit = next((i for i in range(pos, len(lines)) if keys[i] and (keys[i] == t or (len(keys[i]) >= 12 and t.startswith(keys[i])))), None)
            if hit is not None:
                pos = hit + 1
                while hit + 1 < len(lines) and lines[hit].lstrip().startswith("|") and lines[hit + 1].lstrip().startswith("|"):
                    hit += 1  # 標題在表格裡：標記放到表格結束後，不切斷表格
                extra.setdefault(hit, []).append(f"[[FIG {f['id']}]]")
        # 標記併在標題那一行（不新增行），regions 的行號才不會位移
        return [l + "".join("\n" + x for x in extra.get(i, [])) for i, l in enumerate(lines)]

    def build_chunks(self) -> list[dict]:
        """依 regions 切段；每段超過上限就在小節標題處切開。頁首頁尾（noise）先濾掉。"""
        lines = self.source_lines()
        head = re.compile(r"^(\d+\.\d+(\.\d+)*|\d+\.0|(TABLE|Table|FIGURE|Figure) " + FIG_ID + r")\s")
        out = []
        for r in self.cfg["regions"]:
            seg = [l for l in lines[r["start"] - 1:min(r["end"], len(lines))] if not self.is_noise(l)]
            # 頁首被當成表頭列濾掉後，留下的「| --- |」分隔列會讓後面的列變成沒有表頭的壞表格 → 一起拿掉
            kept: list[str] = []
            for l in seg:  # 看「已保留的」上一行：連續兩個頁首表格時第二個分隔列也要拿掉
                if not (re.fullmatch(r"\|(\s*:?-{3,}:?\s*\|)+", l.strip()) and not (kept and kept[-1].strip().startswith("|"))):
                    kept.append(l)
            seg = kept
            lim = 14000 if r["kind"] == "deep" else 22000
            buf, size, part = [], 0, 1
            for l in seg:
                if buf and size > lim and (head.match(l) or not l.strip() or size > lim * 1.4):
                    out.append({"region": r["name"], "kind": r["kind"], "part": part, "text": "\n".join(buf)})
                    buf, size, part = [], 0, part + 1
                buf.append(l)
                size += len(l) + 1
            if buf and "".join(buf).strip():  # 濾掉頁首頁尾後只剩空行的尾段不另成一段（不然會白白呼叫一次 API）
                out.append({"region": r["name"], "kind": r["kind"], "part": part, "text": "\n".join(buf)})
        for i, c in enumerate(out, 1):
            c["id"] = f"{i:03d}"
        return out


def chapter_heads(src_lines: list[str]) -> list[tuple[int, int, str, bool]]:
    """找章標題：(行號, 章號, 標題, 是否「N.0」寫法)。
    內文常有看起來像章標題的行（TI「1 ADJUST」、ST「8 MHz」「32 PA11」），所以只取「章號依序遞增」的最長一串
    （允許跳號 1，因為雙欄封面常把第 1、3 章擠在同一行）；目錄行（點線、行尾頁碼）不算。"""
    cand = []
    for i, l in enumerate(src_lines):
        s = re.sub(r"\s+", " ", l.strip())
        m = CHAPTER.match(s)
        if not m or DOT_LEADER.search(s) or re.search(r"\s\d+$", s) or re.search(NOISE_DEFAULT + r"|Copyright|Feedback|www\.", m.group(3)):
            continue  # 目錄行、頁尾（TI 每頁「2 Submit Document Feedback Copyright ©…」的頁碼會排成遞增串）
        title = m.group(3).strip()
        if not re.search(r"[a-z]{3,}|[A-Z]{4,}", title) or re.fullmatch(r"[A-Z]?[a-z]?Hz.*|[A-Z]{1,3}\d.*", title):
            continue  # 「8 MHz」「32 PA11」這類不是章
        cand.append((i + 1, int(m.group(1)), title, m.group(2) == ".0"))  # 只有「3.0」算 dot0；NXP「1.」不算
    # 最長遞增鏈（章號差 1 或 2），長度相同取起始章號小的
    def score(ch: list) -> float:  # 章數多優先；跳號扣分（頁碼串常是每次 +2）
        return len(ch) - 0.6 * sum(1 for x, y in zip(ch, ch[1:]) if y[1] - x[1] == 2)
    best: list = []
    n = len(cand)
    chain_from: list[list] = [[] for _ in range(n)]
    for i in range(n - 1, -1, -1):
        nxt = [chain_from[j] for j in range(i + 1, n) if 1 <= cand[j][1] - cand[i][1] <= 2 and cand[j][3] == cand[i][3]]
        chain_from[i] = [cand[i]] + max(nxt, key=score, default=[])
        if score(chain_from[i]) > score(best) or (score(chain_from[i]) == score(best) and best and cand[i][1] < best[0][1]):
            best = chain_from[i]
    if len(best) < 3:
        return []
    # 章之間平均不到 8 行＝編號清單，不是章（Intersil 封裝圖附註「1 Dimensions are in millimeters.」…「6 …」，2026-12-07 ISL29125）
    if (best[-1][0] - best[0][0]) / (len(best) - 1) < 8:
        return []
    return best


# 書籤裡不是章的項目：目錄（NXP 放在最後「22. Contents」；Infineon「List of tables／figures」）、單張表或圖（ST「Table 1. Device summary」）
SKIP_OUTLINE = re.compile(r"^(\d{1,2}\.?\s+)?(table of contents|contents|list of tables|list of figures)\s*$|^(table|figure|fig\.?)\s+\d", re.I)


def outline_heads(toc: list, src_lines: list[str]) -> list[tuple[int, int | None, str, bool]]:
    """PDF 書籤第一層 → 章（行號、章號或 None、標題、是否 3.0 寫法）。2026-12-07 實測七份（Microchip、TI、ST、ADI、NXP）都有書籤，
    且比文字偵測完整（ADI 章沒編號、TI 雙欄封面的第 1、3 章、LD1117 只在目錄出現的章都抓得到）。
    依序在文字裡找標題所在行（跳過目錄行）；找不到的章略過（內容會併進前一章）。"""
    def norm(s: str) -> str:
        return re.sub(r"[^a-z0-9]", "", s.lower())
    heads, pos = [], 0
    nlines = [norm(l) for l in src_lines]
    for lvl, title, _page, *_ in toc:
        if lvl != 1 or SKIP_OUTLINE.search(title.strip()):
            continue
        key = norm(title)[:40]
        if len(key) < 3:
            continue
        hit = next((i for i in range(pos, len(src_lines)) if nlines[i].startswith(key) and not DOT_LEADER.search(src_lines[i])
                    and not re.search(r"\s\d+$", src_lines[i].strip())), None)
        if hit is None:  # 雙欄封面：「1 Features 3 Description」擠在一行，標題在行中間
            hit = next((i for i in range(pos, min(len(src_lines), pos + 400)) if key in nlines[i] and not DOT_LEADER.search(src_lines[i])), None)
        if hit is None:
            continue
        m = re.match(r"^(\d{1,2})(\.0|\.)?\s+(.*)$", title.strip())
        heads.append((hit + 1, int(m.group(1)) if m else None, (m.group(3) if m else title).strip(), bool(m and m.group(2) == ".0")))
        pos = hit + 1
    return heads


def auto_regions(src_lines: list[str], toc: list | None = None, heads: list | None = None) -> list[dict]:
    """依章自動分區；表格為主的章（暫存器、電氣特性、規格、時序、封裝、附錄…）用 table，其餘 deep。
    章優先取 PDF 書籤（toc），對到 3 章以上才用；否則用文字偵測（chapter_heads）。第一章之前（封面特色、目錄）另成一區 deep。
    heads：init 已算好（文字偵測的章經 PDF 字型確認過）就直接用。"""
    if heads is None:
        heads = outline_heads(toc, src_lines) if toc else []
        if len(heads) < 3:
            heads = chapter_heads(src_lines)
    regions = []
    if heads and heads[0][0] > 1:
        regions.append({"start": 1, "end": heads[0][0] - 1, "name": "封面特色與目錄", "kind": "deep"})
    for k, (ln, num, t, _) in enumerate(heads):
        end = heads[k + 1][0] - 1 if k + 1 < len(heads) else 999999
        label = t if t != t.upper() else t.title()
        regions.append({"start": ln, "end": end, "name": f"第 {num} 章 {label}" if num is not None else label,
                        "kind": "table" if TABLE_HINT.search(t) else "deep"})
    if not regions:
        regions = [{"start": 1, "end": 999999, "name": "全文", "kind": "deep"}]
    return regions


def detect_noise(src_lines: list[str], title: str, pages: int, heads: list | None = None) -> list[str]:
    """頁首頁尾：重複出現（≥ 頁數的 15%，至少 4 次）且含型號、網址、文件編號或頁碼的短行。
    只看這些特徵，不會把「Reserved」「Symbol」這類重複的內文當成雜訊。
    heads（有編號的章）：每頁頁首印「章名」（Infineon「Functional description」）或「型號 章號. 章名」（Renesas「RL78/I1D 2. ELECTRICAL
    SPECIFICATIONS」）只出現在該章的頁，次數不夠多 → 出現 2 次以上就算（真正的章標題帶章號、前面沒有型號，不受影響）。"""
    from collections import Counter
    def flat(l: str) -> str:  # 表格列（markitdown 把頁首併進表格）只看有字的格
        l = l.strip()
        return " ".join(x.strip() for x in l.strip("|").split("|") if x.strip()) if l.startswith("|") else l
    c = Counter(l.strip() for l in src_lines if 2 < len(l.strip()) < 120 and not l.strip().startswith("|"))
    tc = Counter(flat(l) for l in src_lines if l.strip().startswith("|") and 2 < len(flat(l)) < 120)
    hdr = set()
    for _, num, t, dot0 in heads or []:
        if num is None:
            continue  # ADI 的章沒編號：章標題本身就是「SPECIFICATIONS」，不能當頁首刪
        for form in (t, f"{num}{'.0' if dot0 else '.'} {t}", f"{num} {t}"):
            hdr |= {form.lower(), f"{title} {form}".lower()}
    for s, n in list(c.items()) + list(tc.items()):
        if n >= 2 and s.lower() in hdr and not re.match(r"^\d", s):
            hdr.add("@" + s)
    key = re.escape(re.split(r"[ ,/]", title)[0]) if title else "^$"
    out = []
    for s, n in c.items():
        if n >= max(4, int(pages * 0.15)) and (re.search(key, s) or re.search(r"www\.|Rev\.? \d|page \d|\d+/\d+$|©|Product Folder", s)):
            out.append(s)
        elif n >= max(6, int(pages * 0.6)) and 12 <= len(s) < 80:  # 太短的是圖表裡的字（onsemi「out」「(Pb−Free)」）
            out.append(s)  # 六成以上的頁都有的短行＝頁首（NXP「NXP Semiconductors」「16-channel, 12-bit PWM … controller」）
    out += [h[1:] for h in hdr if h.startswith("@") and h[1:] not in out]
    return sorted(out)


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
