"""chunks/ 的譯文 → 仿原書版面的 HTML → Chrome／Edge 無頭模式印 PDF。

版面：Letter、右上角型號＋粗線、頁尾左原文版權｜非官方中文整理版、右文件編號＋頁碼、章（X.0）換頁、標題依編號深度分級、
黑框表格（短格置中、分組列橫跨整列）、圖插回（有 [[FIG X-Y]] 標記放標記處，否則放原小節後）、封面雙欄、自動目錄、「說明」標「譯註」。
經驗（2026-12-04 KSZ8863）：表名放進表格第一列或緊貼表格沒空行，Markdown 會丟欄或整張表變文字 → fix_tables；
LaTeX 的 \\_、\\sim、$|x|$ 會切錯欄 → clean_latex 要在 fix_tables 之前；每次都跑 check_cells 核對儲存格不可少。
"""
from __future__ import annotations

import html as H
import json
import re
import subprocess
from pathlib import Path

from .common import FIG_ID, Doc
from .figures import load_trans

CHROME = [Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
          Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
          Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"), Path("/usr/bin/google-chrome"), Path("/usr/bin/chromium")]

CSS = """
@page { size: letter; margin: 62pt 56pt 52pt 56pt;
  @top-right { content: "{TITLE}"; font: bold 21pt Arial, "Microsoft JhengHei"; vertical-align: bottom; padding-bottom: 4pt; border-bottom: 2.2pt solid #000; width: 100%; text-align: right; }
  @bottom-left { content: "{COPY}｜非官方中文整理版"; font: 7.5pt Arial, "Microsoft JhengHei"; vertical-align: top; padding-top: 4pt; border-top: 0.8pt solid #000; }
  @bottom-right { content: "{DOCID} 中文整理版－第 " counter(page) " 頁"; font: 7.5pt Arial, "Microsoft JhengHei"; vertical-align: top; padding-top: 4pt; border-top: 0.8pt solid #000; } }
@page :first { @top-right { content: none; border: none; } }
body { font-family: Arial, "Microsoft JhengHei", "PingFang TC", "Noto Sans CJK TC", sans-serif; font-size: 9pt; line-height: 1.5; color: #000; }
p { margin: 0 0 5pt; text-align: justify; }
h1.l1 { font-size: 12.5pt; margin: 0 0 8pt; break-before: page; break-after: avoid; }
h2.l2 { font-size: 11pt; margin: 12pt 0 5pt; break-after: avoid; }
h3.l3 { font-size: 10pt; font-weight: normal; margin: 10pt 0 4pt; break-after: avoid; }
h4.l4 { font-size: 9.5pt; font-weight: normal; margin: 8pt 0 3pt; break-after: avoid; }
h4.lx { font-size: 9.5pt; margin: 8pt 0 3pt; break-after: avoid; }
.num { display: inline-block; min-width: 46pt; }
ul, ol { margin: 2pt 0 5pt; padding-left: 14pt; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 8pt; font-size: 7.8pt; line-height: 1.35; }
th { font-weight: bold; text-align: center; }
th, td { border: 0.7pt solid #000; padding: 2pt 3pt; vertical-align: middle; }
td.c { text-align: center; } td.grp { text-align: center; font-weight: bold; }
tr { break-inside: avoid; } thead { display: table-header-group; }
blockquote { margin: 4pt 0 6pt; padding: 3pt 6pt; border-left: 2.5pt solid #888; background: #f3f3f3; font-size: 8.3pt; }
blockquote p { margin: 0; }
code { font-family: Consolas, monospace; font-size: 8.2pt; }
p.tcap, .fig .cap { font-weight: bold; font-size: 9pt; margin: 8pt 0 3pt; text-align: left; break-after: avoid; }
p.tcap .num, .fig .cap .num { min-width: 70pt; }
.fig { margin: 10pt 0; break-inside: avoid; } .fig img { display: block; }
.cover .top { display: flex; justify-content: flex-end; border-bottom: 2.2pt solid #000; padding-bottom: 4pt; font: bold 30pt Arial; }
.cover .sub { text-align: center; font: bold 17pt "Times New Roman", "Microsoft JhengHei", serif; margin: 12pt 0 10pt; }
.cover .warn { margin: 6pt 0; padding: 4pt 6pt; border: 0.8pt solid #c60; font-size: 8pt; }
.cover .cols { column-count: 2; column-gap: 22pt; font-size: 8.6pt; }
.cover .cols h2, .cover .cols h3, .cover .cols h4 { font-size: 10.5pt; margin: 6pt 0 3pt; break-after: avoid; }
.cover .cols h1 { column-span: all; font-size: 14pt; margin: 4pt 0 8pt; }
.toc { break-before: page; } .toc h1 { font-size: 12.5pt; } .toc a { color: #000; text-decoration: none; }
.toc .t1 { font-weight: bold; margin-top: 4pt; } .toc .t2 { padding-left: 18pt; }
"""

LATEX_SUBS = [
    (r"\\_", "\x00"), (r"\^\s*\\circ\s*", "°"), (r"\\circ", "°"), (r"\\text\{([^}]*)\}", r"\1"), (r"\\mathrm\{([^}]*)\}", r"\1"),
    (r"\\mu\s*", "µ"), (r"\\Omega", "Ω"), (r"\\pm\s*", "±"), (r"\\times\s*", "×"), (r"\\le(q)?\s*", "≤"), (r"\\ge(q)?\s*", "≥"),
    (r"\\sim\s*", "～"), (r"\\approx\s*", "≈"), (r"\\cdot\s*", "·"), (r"\\infty", "∞"), (r"\^\{?2\}?", "²"), (r"\^\{?3\}?", "³"),
    (r"_\{([^}]*)\}", r"<sub>\1</sub>"), (r"_([0-9a-zA-Z]+)", r"<sub>\1</sub>"), (r"\x00", "_"), (r"\|", r"\\|"),
]


def clean_latex(md: str) -> str:
    """只在 $…$ 內、且像 LaTeX（含 \\ ^ _）時轉 Unicode；$5 與 $6 這類原樣保留。"""
    def fix(m: re.Match) -> str:
        s = m.group(1)
        if not re.search(r"[\\^_]", s):
            return m.group(0)
        for pat, rep in LATEX_SUBS:
            s = re.sub(pat, rep, s)
        return re.sub(r"\\(?!\|)", "", s).strip()  # 殘留反斜線拿掉，但保留跳脫的 \|（表格欄位）
    return re.sub(r"\$([^$\n]{1,80})\$", fix, md)


def split_row(line: str) -> list[str]:
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") else s
    return [c.strip() for c in re.split(r"(?<!\\)\|", s)]


def is_sep(cells: list[str]) -> bool:
    return any(cells) and all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c)


def fix_tables(txt: str) -> str:
    """表頭只有一格且是「表 X-Y」→ 移出當表名；表頭補到全表最大欄數；表格前一定空一行。"""
    lines, out, i = txt.split("\n"), [], 0
    while i < len(lines):
        if not lines[i].lstrip().startswith("|"):
            out.append(lines[i])
            i += 1
            continue
        j = i
        while j < len(lines) and lines[j].lstrip().startswith("|"):
            j += 1
        body = [r for r in (split_row(l) for l in lines[i:j]) if not is_sep(r)]
        cap = None
        if len(body) > 1 and len(body[0]) == 1 and re.match(r"^\**\s*表\s*" + FIG_ID, body[0][0]):
            cap, body = body[0][0].strip("* "), body[1:]
        n = max(len(r) for r in body) if body else 0
        if cap:
            out += ["", f"**{cap}**", ""]
        if out and out[-1].strip():
            out.append("")
        if body:
            body = [r + [""] * (n - len(r)) for r in body]
            out += ["| " + " | ".join(body[0]) + " |", "|" + "|".join([" --- "] * n) + "|"]
            out += ["| " + " | ".join(r) + " |" for r in body[1:]]
        i = j
    return "\n".join(out)


def normalize_figs(txt: str) -> str:
    # Gemini 有時照抄原文寫成 [[Figure 2]]／[[Figure2]]（Infineon 轉文字後「Figure2」黏在一起）→ 統一成 [[FIG 2]]，
    # 否則標記原樣印在頁面上、圖只能退回依小節放（2026-12-07 TLE4964 實測 20 個）
    txt = re.sub(r"\[\[\s*(?:FIGURE|Figure|Fig\.?|FIG|圖)\s*(" + FIG_ID + r"|P\d+-\d+)\s*\]\]", r"[[FIG \1]]", txt)
    txt = re.sub(r"^(?:#{1,6}\s*|\*\*)圖\s*(" + FIG_ID + r")[:：][^\n]*\n+(?:```.*?```\n?)?", r"[[FIG \1]]\n", txt, flags=re.S | re.M)
    return re.sub(r"^>\s*說明[:：]\s*[（(]?略過圖\s*(" + FIG_ID + r")[^\n]*$", r"[[FIG \1]]", txt, flags=re.M)


def md_to_html(txt: str) -> str:
    import markdown  # 選用相依：pip install markdown
    txt = clean_latex(re.sub(r"<!--.*?-->", "", txt, flags=re.S))
    txt = normalize_figs(txt)
    # 英文表名統一成「表 X：」（Microchip「TABLE 4-14:」、TI「Table 6-1.」、ST「Table 5.」）
    txt = re.sub(r"^(#{0,6}\s*\**\s*)(?:TABLE|Table)\s+(" + FIG_ID + r")\s*[.:]", r"\1表 \2：", txt, flags=re.M)
    txt = fix_tables(txt)
    txt = re.sub(r"^#{0,6}\s*\**\s*(表\s*" + FIG_ID + r")\s*[:：]\s*(.*?)\**\s*$",
                 lambda m: f'\n<p class="tcap"><span class="num">{m.group(1)}：</span>{m.group(2).strip("* ")}</p>\n', txt, flags=re.M)
    txt = re.sub(r"^(\s*>\s*)說明[:：]", r"\1**譯註：**", txt, flags=re.M)
    out = markdown.markdown(txt, extensions=["tables", "sane_lists"])

    def span_row(m: re.Match) -> str:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", m.group(0), flags=re.S)
        if len(cells) > 2 and cells[0].strip() and not any(c.strip() for c in cells[1:]):
            return f'<tr><td colspan="{len(cells)}" class="grp">{cells[0]}</td></tr>'
        return m.group(0)
    out = re.sub(r"<tr>\s*(?:<td[^>]*>.*?</td>\s*)+</tr>", span_row, out, flags=re.S)
    return re.sub(r"<table>.*?</table>", center_columns, out, flags=re.S)


def center_columns(m: re.Match) -> str:
    """整欄一起決定對齊：該欄每一格都在 14 字以內才整欄置中，否則整欄靠左。
    以前逐格判斷，同一欄短的置中、長的靠左（He et al. 2016 表 6 第一欄「ResNet-20」置中、「Highway [42, 43]」靠左，2026-12-21）。
    橫跨整列的分組列（class="grp"）不參與計算。"""
    table = m.group(0)
    plain = lambda c: len(re.sub(r"<[^>]+>", "", c).strip())
    rows = [re.findall(r"<td([^>]*)>(.*?)</td>", r, flags=re.S) for r in re.findall(r"<tr>(.*?)</tr>", table, flags=re.S)]
    width: dict[int, int] = {}
    for cells in rows:
        if any("class=" in attrs for attrs, _ in cells):
            continue
        for k, (_, c) in enumerate(cells):
            width[k] = max(width.get(k, 0), plain(c))

    def row(rm: re.Match) -> str:
        k = -1

        def cell(cm: re.Match) -> str:
            nonlocal k
            k += 1
            if "class=" in cm.group(1) or width.get(k, 99) > 14:
                return cm.group(0)
            return f'<td{cm.group(1)} class="c">{cm.group(2)}</td>'
        return re.sub(r"<td([^>]*)>(.*?)</td>", cell, rm.group(0), flags=re.S)
    return re.sub(r"<tr>.*?</tr>", row, table, flags=re.S)


def table_cells(txt: str) -> list[str]:
    cells = []
    for line in fix_tables(txt).split("\n"):
        if line.lstrip().startswith("|") and not is_sep(r := split_row(line)):
            cells += [re.sub(r"[*`]|<br>", "", c).strip() for c in r if c.strip()]
    return cells


def check_cells(d: Doc, html: str) -> list[str]:
    """每個表格儲存格的文字都要出現在輸出 HTML 的表格裡（防整欄消失）。兩邊用同一套正規化。"""
    def norm(s: str) -> str:
        return re.sub(r"[\s*`\\]", "", re.sub(r"</?[a-zA-Z][^<>]*>", "", s))
    got = norm(H.unescape(" ".join(re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", html, flags=re.S))))
    lost = []
    for f in sorted(d.chunks.glob("*.md")):
        for c in table_cells(clean_latex(re.sub(r"<!--.*?-->", "", f.read_text(encoding="utf-8"), flags=re.S))):
            p = norm(H.unescape(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", c)))
            if p and p not in got and not re.match(r"^表" + FIG_ID, p):
                lost.append(f"{f.stem}: {c[:40]}")
    return lost


def norm_num(n: str) -> str:
    return n[:-2] if n.endswith(".0") else n


def relevel(html: str, toc: list, dot0: bool = True) -> str:
    """dot0：章號顯示成「3.0」（Microchip）或「3」（TI、ST），照原書寫法（init 偵測後寫進 chapter_dot0）。"""
    def rep(m: re.Match) -> str:
        inner = m.group(2).strip()
        nm = re.match(r"^\s*(\d+(?:\.\d+)*)\.?\s+(.*)$", re.sub(r"<[^>]+>", "", inner), re.S)
        if not nm:
            return f'<h4 class="lx">{inner}</h4>'
        num, title = nm.group(1), nm.group(2)
        num = norm_num(num) + (".0" if dot0 and norm_num(num).isdigit() else "")
        depth = len(norm_num(num).split("."))
        anchor = "s" + norm_num(num).replace(".", "-")
        if depth <= 2:
            toc.append((depth, num, title, anchor))
        tag, cls = {1: ("h1", "l1"), 2: ("h2", "l2"), 3: ("h3", "l3")}.get(depth, ("h4", "l4"))
        return f'<{tag} class="{cls}" id="{anchor}" data-sec="{norm_num(num)}"><span class="num">{num}</span>{H.escape(title)}</{tag}>'
    return re.sub(r"<h([1-6])>(.*?)</h\1>", rep, html, flags=re.S)


def fig_html(d: Doc, f: dict, trans: dict) -> str:
    t = trans.get(f["id"], {}).get("title") or f["title"]
    w = min(100.0, (f["rect"][2] - f["rect"][0]) / float(d.cfg.get("content_width", 488)) * 100)
    num = "" if f.get("uncaptioned") else f'<span class="num">圖 {f["id"]}：</span>'  # 原書沒有圖號的圖只放標題
    return (f'<div class="fig"><div class="cap">{num}{H.escape(t)}</div>'
            f'<img src="figs/fig_{f["id"]}.png" style="width:{w:.1f}%"></div>')


ORPHAN = re.compile(r"<p>\s*(?:<code>)?\[\[FIG\s*([^\]]*)\]\](?:</code>)?\s*</p>|\[\[FIG\s*([^\]]*)\]\]")


def strip_orphans(html: str) -> tuple[str, list]:
    """放完圖後還留著的 [[FIG …]]：原書找不到這張圖（Gemini 替沒圖說的圖自編號碼「[[FIG 3-1]]」、封裝圖寫「[[FIG]]」，
    2026-12-07 AT24C256C）。移除標記免得印在頁面上，並回報讓人對原書補圖。"""
    found: list = []
    html = ORPHAN.sub(lambda m: found.append((m.group(1) or m.group(2) or "（無編號）").strip()) or "", html)
    return html, found


def insert_figures(d: Doc, html: str) -> tuple[str, list]:
    fj = d.figs / "figs.json"
    if not fj.exists():
        return html, []
    figs = json.loads(fj.read_text(encoding="utf-8"))
    trans = load_trans(d)
    rest = []
    for f in figs:
        pat = re.compile(r"<p>\s*(?:<code>)?\[\[FIG " + re.escape(f["id"]) + r"\]\](?:</code>)?\s*</p>|\[\[FIG " + re.escape(f["id"]) + r"\]\]")
        if pat.search(html):
            html = pat.sub(lambda _: fig_html(d, f, trans), html, count=1)
            html = pat.sub("", html)
        else:
            rest.append(f)
    heads = [(m.start(), m.group(1)) for m in re.finditer(r'<h[1-4] class="l\d" id="[^"]+" data-sec="([^"]+)"', html)]
    ins, unplaced = [], []
    for k, f in enumerate(rest):
        sec = norm_num(f["section"])
        pos = None
        for cand in (sec, sec.rsplit(".", 1)[0], sec.split(".")[0]):
            idx = [i for i, (_, s) in enumerate(heads) if s == cand]
            if idx:
                i, dep = idx[0], len(cand.split("."))
                nxt = next((p for p, s in heads[i + 1:] if len(s.split(".")) <= dep or not s.startswith(cand + ".")), len(html))
                sub = next((p for p, s in heads[i + 1:] if s.startswith(cand + ".")), None)
                pos = min(x for x in (sub, nxt) if x is not None) if cand == sec else nxt
                break
        if pos is None:
            unplaced.append(f["id"])
        else:
            ins.append((pos, k, fig_html(d, f, trans)))
    for pos, _, frag in sorted(ins, reverse=True):
        html = html[:pos] + frag + html[pos:]
    return html, unplaced


def build(d: Doc) -> int:
    chunks = d.build_chunks()
    missing = [c["id"] for c in chunks if not (d.chunks / f"{c['id']}.md").exists()]
    cover, body = "", []
    for c in chunks:
        f = d.chunks / f"{c['id']}.md"
        if f.exists():
            txt = f.read_text(encoding="utf-8")
            if c is chunks[0] and not re.match(r"^\d+\.0", c["text"].strip()):
                cover += txt
            else:
                body.append(md_to_html(txt))
    cover = re.split(r"^#+\s*目錄.*$", cover, maxsplit=1, flags=re.M)[0]
    toc: list = []
    body_html, unplaced = insert_figures(d, relevel("\n".join(body), toc, d.cfg.get("chapter_dot0", True)))
    body_html, orphans = strip_orphans(body_html)
    toc_html = "".join(f'<div class="t{dp}"><a href="#{a}">{H.escape(n)}　{H.escape(t)}</a></div>' for dp, n, t, a in toc)
    cfg = d.cfg
    css = CSS.replace("size: letter", "size: " + cfg.get("page_size", "letter")).replace("{TITLE}", cfg.get("title", "")).replace("{COPY}", "原文 " + cfg.get("copyright", "")).replace("{DOCID}", cfg.get("doc_id", ""))
    # 副標要中文才放（init 從原書抓到的是英文，例如 ST「Adjustable and fixed low drop…」；中文標題本來就在封面內容裡）
    sub = cfg.get("subtitle", "") if any("一" <= ch <= "鿿" for ch in cfg.get("subtitle", "")) else ""
    warn = f'<div class="warn">尚未完成的段落：{"、".join(missing)}</div>' if missing else ""
    html = (f'<!DOCTYPE html><html lang="zh-Hant-TW"><head><meta charset="utf-8"><title>{H.escape(cfg.get("title", ""))} 中文整理版</title>'
            f'<style>{css}</style></head><body><section class="cover"><div class="top">{H.escape(cfg.get("title", ""))}</div>'
            f'<div class="sub">{H.escape(sub)}</div>{warn}<div class="cols">{md_to_html(cover)}</div></section>'
            f'<section class="toc"><h1>目錄</h1>{toc_html}</section>{body_html}</body></html>')
    name = cfg.get("output_name") or f"{cfg.get('title', 'doc').replace('/', '_')}_繁中整理"
    h, p = d.root / f"{name}.html", d.root / f"{name}.pdf"
    h.write_text(html, encoding="utf-8")
    lost = check_cells(d, html)
    print(f"[核對] 表格儲存格遺失 {len(lost)} 格" + ("：" + "；".join(lost[:10]) if lost else ""))
    exe = next((c for c in CHROME if c.exists()), None)
    if not exe:
        print("找不到 Chrome／Edge，只產出 HTML：", h)
        return 1
    subprocess.run([str(exe), "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files",
                    f"--print-to-pdf={p}", h.as_uri()], check=True, capture_output=True, timeout=300)
    print(f"[PDF] {p}（未完成 {len(missing)} 段，未放入的圖 {unplaced or '無'}）")
    if orphans:
        print(f"[核對] 譯文有標記但原書找不到的圖 {orphans}：多半是原書沒有圖說的圖，對照原書頁面決定要不要補（doctrans.json 設 fig_uncaptioned: true 後重跑 figures）")
    return 0 if not lost else 4
