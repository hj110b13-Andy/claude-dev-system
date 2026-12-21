"""雙欄排版（學術論文）的原文擷取。

markitdown 處理雙欄論文會把左右欄逐行交錯、吃掉單字間的空格、誤判成表格
（2026-12-21 He et al. 2016 ResNet 論文 arXiv:1512.03385：「1.Introduction unsurprising) and then degrades」左欄標題接右欄內文），
Gemini 只因為認得這篇名作才拼得回來；不知名的論文會整段錯亂，verify 也無法比對。這裡改用 pymupdf 依欄位順序擷取。"""
from __future__ import annotations
import re

LIGATURES = str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"})  # LaTeX 論文的連字


# 章節標題長相：「1. Introduction」「3.1. Residual Learning」「A. Object Detection Baselines」「Abstract」「References」。
# 表格裡加粗的最佳數字（「21.43」「5.71」）、加粗的列名（「ResNet-152」）不算，切開會讓表格順序亂掉（2026-12-21 實測）
HEADING = re.compile(r"^(\d+(\.\d+)*\.?\s+[A-Z]|[A-Z]\.\s+[A-Z]|[A-Z][a-z]+(\s[A-Za-z][a-z]*){0,4}$)")


def _bold(ln) -> bool:
    return all((sp["flags"] & 16) or "bold" in sp["font"].lower() for sp in ln["spans"] if sp["text"].strip())


def _join(rows: list[str]) -> str:
    """同一段的各行接起來；斷字連回：「dif-」＋小寫開頭的下一行 → 「dif」接下一行。"""
    rows = [r.translate(LIGATURES) for r in rows]
    text = rows[0]
    for r in rows[1:]:
        text = text[:-1] + r if re.search(r"[a-z]-$", text) and r[:1].islower() else text + " " + r
    return text


def _blocks(page) -> list[tuple[float, float, float, float, str]]:
    """頁面文字段落（只取水平文字：arXiv 左側直排浮水印、旋轉的圖中文字不算）。
    粗體短行（章節標題「1. Introduction」）自成一段：標題常和前後文字併在同一個區塊，併進去就抓不到章。"""
    out = []
    for b in page.get_text("dict")["blocks"]:
        lines = [ln for ln in b.get("lines", []) if abs(ln["dir"][0] - 1) < 1e-3 and abs(ln["dir"][1]) < 1e-3
                 and any(sp["text"].strip() for sp in ln["spans"])]
        groups: list[list] = []
        for ln in lines:
            text = " ".join(sp["text"].strip() for sp in ln["spans"] if sp["text"].strip())
            head = _bold(ln) and len(text) < 80 and bool(HEADING.match(text))
            if head or not groups or groups[-1][0]:
                groups.append([head, [ln]])
            else:
                groups[-1][1].append(ln)
        for _head, lns in groups:
            rows = [" ".join(sp["text"].strip() for sp in ln["spans"] if sp["text"].strip()) for ln in lns]
            x0 = min(ln["bbox"][0] for ln in lns); y0 = min(ln["bbox"][1] for ln in lns)
            x1 = max(ln["bbox"][2] for ln in lns); y1 = max(ln["bbox"][3] for ln in lns)
            out.append((x0, y0, x1, y1, _join(rows)))
    return out


def is_two_column(doc, sample: int = 6) -> bool:
    """長段落（>80 字）有七成以上只佔半頁寬、而且左右兩半都有 → 雙欄。"""
    left = right = full = 0
    for page in list(doc)[:sample]:
        mid = page.rect.width / 2
        for x0, _y0, x1, _y1, t in _blocks(page):
            if len(t) < 80:
                continue
            if x1 <= mid + 5:
                left += 1
            elif x0 >= mid - 5:
                right += 1
            else:
                full += 1
    n = left + right + full
    return n >= 6 and (left + right) / n >= 0.7 and min(left, right) >= 0.25 * (left + right)


def is_paper(doc) -> bool:
    """學術論文：有獨立一行的「Abstract」與「References」（規格書沒有）。雙欄的規格書（ADI）仍走 markitdown，
    因為暫存器表、電氣特性表的欄位要靠 markitdown 的表格結構保留。"""
    # 逐行看（標題常和作者、圖中標籤併在同一個區塊）
    heads = {" ".join(sp["text"].strip() for sp in ln["spans"]).strip().lower()
             for page in doc for bl in page.get_text("dict")["blocks"] for ln in bl.get("lines", [])}
    return bool(heads & {"abstract"}) and bool(heads & {"references", "bibliography"})


def use_columns(doc) -> bool:
    """改用欄位順序擷取的條件：雙欄排版而且是學術論文。"""
    return is_two_column(doc) and is_paper(doc)


def extract(doc) -> str:
    """依閱讀順序輸出：同一頁以橫跨兩欄的區塊（標題、跨欄圖表）為分隔，每段先左欄、再右欄；區塊之間空一行。"""
    paras = []
    for page in doc:
        mid = page.rect.width / 2
        bl = sorted(_blocks(page), key=lambda b: (b[1], b[0]))
        spans = [b for b in bl if b[0] < mid - 5 and b[2] > mid + 5]
        cols = [b for b in bl if b not in spans]
        cuts = [b[1] for b in spans] + [page.rect.height + 1]
        prev = -1.0
        for k, cut in enumerate(cuts):
            seg = [b for b in cols if prev <= b[1] < cut]
            for b in sorted([b for b in seg if b[0] < mid], key=lambda b: b[1]) + sorted([b for b in seg if b[0] >= mid], key=lambda b: b[1]):
                paras.append(b[4])
            if k < len(spans):
                paras.append(spans[k][4])
            prev = cut
    return "\n\n".join(paras) + "\n"
