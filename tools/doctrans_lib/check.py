"""品質檢查兩道：review（Gemini 逐段語意審閱，抓意思翻錯）＋ verify（程式比對數字、編號、名稱有沒有錯漏）。

經驗（2026-12-04 KSZ8863）：verify 只抓得到數字類錯誤（找到「暫存器 175-186」被寫成「17-186」）；
「Tray 譯成管裝」這種數字沒變的意思錯，只有 review 抓得到。兩道都要跑。
verify 的單位正規化只把同一單位的中英文視為相同（位元組＝byte、位元＝bit），bit 與 byte 仍分開比對。
"""
from __future__ import annotations

import json
import re
import time

from .common import FIG_ID, Doc, call_chain, load_key

RPROMPT = """你是資深硬體工程師，負責審閱規格書譯文。以下是 {product} 規格書同一段的英文原文與台灣繁中譯文（譯文是語意整理版，允許改寫語序、加「譯註／說明」）。
只找「意思與原文不符」：數值或單位錯、方向弄反（輸入／輸出、傳送／接收、致能／禁能、1／0）、R/W 或預設值錯、腳位／暫存器／位元對應錯、漏掉影響設計的條件、名詞誤譯（例如 Tray 譯成管裝、bit 與 byte 混用）。
不要挑文風、標點、用詞偏好；正確的意譯不算錯。原文的圖文字可忽略（譯文用 [[FIG X-Y]] 代替）。
只回傳 JSON 陣列（沒有問題回 []），每筆：{"severity":"高|中|低","problem":"一句中文","source":"相關原文","wrong":"譯文中錯誤的原字串（逐字、在譯文中唯一、盡量短）","fix":"替換後字串"}

【英文原文】
<<<
{src}
>>>

【繁中譯文】
<<<
{zh}
>>>"""


def auto_ok(wrong: str, fix: str) -> bool:
    """能不能自動套用：修正會改動任何數字就不行（交人工對原文）。
    2026-12-07 KSZ8863 實測：審閱模型把表 4-15「30-16」改成「15-16」、編造 VP 2.28／2.52、把 I²C tsbs／tsbh 對調——錯的全都牽涉數字。"""
    return bool(wrong and fix and wrong != fix) and re.findall(r"\d+(?:\.\d+)?", wrong) == re.findall(r"\d+(?:\.\d+)?", fix)


def review(d: Doc, ids: list[str], model: str | None = None) -> int:
    """審閱指定段（預設全部）；能精確對上（譯文中唯一）且不改動數字的修正自動套用，其餘列進 review/applied.md 待人工。
    審閱模型也會出錯：待人工項要逐條對原書頁面，不可照單全收。"""
    out = d.root / "review"
    out.mkdir(exist_ok=True)
    (d.chunks / "bak").mkdir(exist_ok=True)
    key = load_key()
    chunks = {c["id"]: c for c in d.build_chunks()}
    ids = ids or list(chunks)
    dead: set[str] = set()
    bad = 0
    for i in ids:
        f = d.chunks / f"{i}.md"
        if not f.exists():
            continue
        zh = f.read_text(encoding="utf-8")
        prompt = RPROMPT.replace("{product}", d.cfg.get("product") or d.cfg.get("title", "")).replace("{src}", chunks[i]["text"]).replace("{zh}", zh)
        res, used = None, ""
        for _ in range(2):
            r = call_chain([model] if model else d.models("review"), key, prompt, dead, log=print)
            if not r:
                break
            try:
                res = json.loads(re.sub(r"^```(?:json)?|```$", "", r[0].strip(), flags=re.M).strip())
                used = r[1]
                break
            except Exception:  # noqa: BLE001
                time.sleep(10)
        if res is None:
            print(f"[失敗] {i}")
            bad += 1
            continue
        (out / f"{i}.json").write_text(json.dumps({"model": used, "issues": res}, ensure_ascii=False, indent=1), encoding="utf-8")
        new, applied, skipped = zh, [], []
        for it in res:
            w, fx = it.get("wrong", ""), it.get("fix", "")
            if auto_ok(w, fx) and new.count(w) == 1:
                new = new.replace(w, fx)
                applied.append(it)
            else:
                skipped.append(it)
        if applied:
            (d.chunks / "bak" / f"{i}.review-前.md").write_text(zh, encoding="utf-8")
            f.write_text(new, encoding="utf-8")
        with (out / "applied.md").open("a", encoding="utf-8") as L:
            L.write(f"\n## {i} {chunks[i]['region']}（{used}）：問題 {len(res)}，自動套用 {len(applied)}，待人工 {len(skipped)}\n")
            L.writelines(f"- ✅〔{it.get('severity')}〕{it.get('problem')}｜「{it.get('wrong')}」→「{it.get('fix')}」\n" for it in applied)
            L.writelines(f"- ⚠ 未套用〔{it.get('severity')}〕{it.get('problem')}｜原文：{str(it.get('source'))[:80]}｜建議「{it.get('fix')}」\n" for it in skipped)
        print(f"[審閱] {i} 問題 {len(res)}，套用 {len(applied)}，待人工 {len(skipped)} model={used}", flush=True)
        time.sleep(13)
    return 3 if bad else 0


UNIT = r"(?:MHz|kHz|GHz|Mbps|Kbps|ns|µs|us|ms|mV|V|mA|µA|uA|A|mW|W|kΩ|Ω|pF|nF|µF|uF|°C|ppm|Hz|bytes?|bits?)"
NUM_UNIT = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s?(" + UNIT + r")(?![A-Za-z])")
HEX = re.compile(r"\b0x[0-9A-Fa-f]+\b")
SEC = re.compile(r"^(\d+\.\d+(?:\.\d+)*)\s+[A-Z0-9]", re.M)
REG = re.compile(r"\b(?:[Rr]egisters?|[Rr]eg\.?)\s*(\d{1,3}(?:\s*[-–/]\s*\d{1,3})*)\b")
IDENT = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b|\b[A-Z]{2,}[0-9]+[A-Z0-9]*\b")


def norm(s: str) -> str:
    s = s.replace("µ", "u").replace("μ", "u").replace("Ω", "ohm").replace("ohms", "ohm")
    s = s.replace("位元組", "byte").replace("位元", "bit")
    s = re.sub(r"(?i)bytes", "byte", s)
    s = re.sub(r"(?i)bits", "bit", s)
    return re.sub(r"\s+", "", s).lower()


def items(text: str) -> dict[str, set[str]]:
    # 原文圖說後面是圖轉出的零散文字，不比（各廠牌：「FIGURE 3-1:」「Figure 7-1.」「Figure 12.」）
    t = re.sub(r"(?:FIGURE|Figure) " + FIG_ID + r"\s*[.:].*?(?=\n\d+\.\d+|\n(?:TABLE|Table) |\Z)", "", text, flags=re.S)
    return {"章節": set(SEC.findall(t)),
            "數值": {f"{a}{b}" for a, b in NUM_UNIT.findall(t)},
            "十六進位": {h.lower() for h in HEX.findall(t)},
            "暫存器": {n for g in REG.findall(t) for n in re.findall(r"\d{1,3}", g)},
            "識別名稱": {x for x in IDENT.findall(t) if not re.fullmatch(r"(TABLE|FIGURE|NOTE|DS\d+.*)", x)}}


def verify(d: Doc, clean=lambda s: s) -> int:
    """逐段比對；缺漏寫 verify_report.md。缺的項目要人工看原文確認（多半是寫法不同或原文筆誤）。"""
    lines, total = ["# 譯文對原文比對報告", ""], 0
    for c in d.build_chunks():
        f = d.chunks / f"{c['id']}.md"
        zh = norm(clean(re.sub(r"<[^>]+>", "", f.read_text(encoding="utf-8")))) if f.exists() else ""
        miss = {}
        for k, vals in items(c["text"]).items():
            m = []
            for v in sorted(vals):
                if k == "暫存器":
                    ok = re.search(rf"(?<!\d){v}(?!\d)", zh)
                elif k == "章節":
                    alt = v[:-2] + "." if v.endswith(".0") else v
                    ok = re.search(rf"(?<![\d.]){re.escape(v)}", zh) or re.search(rf"(?<![\d.]){re.escape(alt)}", zh)
                else:
                    ok = norm(v) in zh
                if not ok:
                    m.append(v)
            if m:
                miss[k] = m
        n = sum(len(v) for v in miss.values())
        total += n
        lines.append(f"## {c['id']} {c['region']} 第{c['part']}段：缺 {n} 項")
        lines += [f"- {k}：{', '.join(v[:60])}" for k, v in miss.items()]
    (d.root / "verify_report.md").write_text("\n".join(lines) + f"\n\n合計缺 {total} 項\n", encoding="utf-8")
    print(f"[比對] 合計缺 {total} 項，見 {d.root / 'verify_report.md'}")
    return 0
