"""保留原版面的翻譯（學術論文預設用這個）：在原 PDF 上把英文換成中文，頁數、分欄、圖表、公式都在原位。

2026-12-21 使用者看過重新排版的 ResNet 論文譯本：「太多地方都變了，要改的跟原本近乎一樣」。
做法：BabelDOC（AGPL-3.0，裝在獨立 venv、以獨立程序執行，不隨本系統散布）負責拆段落與放回版面；譯文由本機的假 OpenAI 伺服器供應，
所以能沿用本系統的 Gemini 金鑰池、術語規則與檢查。流程（工作檔在 <dir>/layout/，可中斷續跑）：
  1. 錄段落 segs.json（BabelDOC 把每段送來翻時記下）→ 2. 翻譯 dict.json（逐段檢查標記、數字、用詞）→ 3. 放回版面
  → 4. 圖表短標籤 labels.json（BabelDOC 放回時字級與位置會跑掉，改由這裡在原位替換）→ 5. 檢查（逐字比對沒有誤刪、斷行、拆字、公式、引用、數字）
  → 6. review.md 逐段英中對照：程式檢查不出譯錯，要有人（或 Claude）整份讀完，再 `layout --reviewed` 標記
人工修正：直接改 dict.json／labels.json 再跑一次，已翻好的不會重翻。
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = "0.8.2"  # 2026-12-21 實測版本
CJK = "\u3000-\u303f\u4e00-\u9fff\uff00-\uffef"
BABELDOC_LIMIT = 7200  # 秒，自己定的：第一次要下載約 330 MB；超過就當卡住，避免無限等（0.74.0）
TOKEN = re.compile(r"\{v\d+\}|</?style[^>]*>")


def venv_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "claude-dev-system" / "babeldoc"


def babeldoc_exe() -> Path:
    v = venv_dir()
    return v / "Scripts" / "babeldoc.exe" if os.name == "nt" else v / "bin" / "babeldoc"


def install() -> int:
    v = venv_dir()
    subprocess.run([sys.executable, "-m", "venv", str(v)], check=True)
    py = babeldoc_exe().parent / ("python.exe" if os.name == "nt" else "python")
    return subprocess.run([str(py), "-m", "pip", "install", "-q", f"babeldoc=={VERSION}"]).returncode


# ---------- 譯文檢查 ----------
def tokens(s: str) -> list[str]:
    return sorted(TOKEN.findall(s))


def numbers(s: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", TOKEN.sub("", s)))


def problems(src: str, zh: str) -> list[str]:
    """譯文的硬性問題：公式／引用標記不一致、少了數字（million／billion 可換算成萬／億）、沒翻、大陸用語。"""
    out = []
    if tokens(src) != tokens(zh):
        out.append(f"標記不一致：原文 {tokens(src)}，譯文 {tokens(zh)}")
    big: dict[str, str] = {}
    for m in re.finditer(r"([\d.]+(?:/[\d.]+)*)\s*(million|billion)", TOKEN.sub("", src)):
        for x in m.group(1).split("/"):
            x = x.strip(".")
            if x:
                big[x] = f"{float(x) * (100 if m.group(2) == 'million' else 10):g}"
    have = numbers(zh)
    miss = sorted(n for n in numbers(src) - have if big.get(n) not in have)
    if miss:
        out.append("少了數字 " + "、".join(miss))
    if not re.search("[\u4e00-\u9fff]", zh):
        out.append("沒有翻成中文")
    if re.search("數據集|网络|卷积|过拟合", zh):
        out.append("用了大陸用語")
    return out


def is_reference(s: str) -> bool:
    """參考文獻條目（保留英文）：一段裡有兩個以上的出處字樣。"""
    return len(s) > 100 and len(re.findall(r"\bIn [A-Z]{3,}|arXiv|\bIEEE\b|\bpages\b|\bpp\.|Transactions|University Press|JMLR|TPAMI|IJCV", s)) >= 2


# ---------- 本機假翻譯伺服器 ----------
def parse_request(content: str) -> list[tuple[int | None, str, str]]:
    """BabelDOC 0.8.2 的兩種請求：整批 JSON（## Here is the input:）與單段（Now translate the following text:）。"""
    if "## Here is the input:" in content:
        return [(x["id"], x["input"], x.get("layout_label", "")) for x in json.loads(content.split("## Here is the input:")[1].strip())]
    return [(None, content.split("Now translate the following text:", 1)[-1].strip(), "")]


def serve(table: dict[str, str], seen: dict[str, str]) -> ThreadingHTTPServer:
    norm = lambda s: re.sub(r"\s+", " ", s).strip()
    look = {norm(k): v for k, v in table.items()}
    lock = threading.Lock()

    class H(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            items = parse_request(body["messages"][-1]["content"])
            with lock:
                for _, t, lab in items:
                    if lab or t not in seen:
                        seen[t] = lab or seen.get(t, "")
            res = [(i, look.get(norm(t), t)) for i, t, _ in items]
            text = res[0][1] if res and res[0][0] is None else json.dumps([{"id": i, "output": v} for i, v in res], ensure_ascii=False)
            r = json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": "local", "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(r)))
            self.end_headers()
            self.wfile.write(r)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def babeldoc(pdf: Path, out: Path, table: dict[str, str]) -> tuple[Path, dict[str, str]]:
    seen: dict[str, str] = {}
    srv = serve(table, seen)
    out.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run([str(babeldoc_exe()), "--openai", "--openai-model", "local", "--openai-base-url", f"http://127.0.0.1:{srv.server_port}/v1",
                            "--openai-api-key", "local", "--files", str(pdf), "--lang-out", "zh-TW", "--output", str(out), "--no-dual",
                            "--no-auto-extract-glossary", "--qps", "40", "--ignore-cache"], env={**os.environ, "PYTHONUTF8": "1"},
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=BABELDOC_LIMIT)
    except subprocess.TimeoutExpired as e:
        (out / "babeldoc.log").write_bytes(e.stdout or b"")
        raise SystemExit(f"BabelDOC 跑超過 {BABELDOC_LIMIT // 60} 分鐘，已停止；見 {out / 'babeldoc.log'}，已翻好的段落不會重翻") from None
    finally:
        srv.shutdown()
        srv.server_close()
    (out / "babeldoc.log").write_bytes(r.stdout or b"")
    hit = sorted(out.glob("*.mono.pdf"), key=lambda p: p.stat().st_mtime)
    if r.returncode or not hit:
        raise SystemExit(f"BabelDOC 失敗（{r.returncode}），見 {out / 'babeldoc.log'}")
    return hit[-1], seen


# ---------- 翻譯 ----------
PROMPT = """把下列英文學術論文段落（{title}）翻成台灣繁體中文，會放回原 PDF 的同一個位置。
規則：
1. 逐段翻譯，每個 id 一段，不合併、不搬移、不增刪內容，不加譯註或說明。段落可能被跨欄或跨頁切成半句，照切開的範圍翻，讓前後接得起來；行尾被切開的英文單字不要留半截。
2. {{v1}} 代表公式或引用編號，<style id='1'>…</style> 代表粗斜體：每個標記都原樣保留、一個不多一個不少，放在語意對應的位置。
3. 數字用阿拉伯數字照原文寫；只有 million／billion 換算成「萬／億」（1.28 million→128 萬、3.6 billion→36 億）。
4. 文字精簡；原文黏字與行尾斷字（「thatthe」「com- pare」）自行還原。英文名詞前後少用「」與（），避免括號被排到行尾。
5. 術語：residual＝殘差、shortcut connection＝捷徑連接、identity mapping＝恆等映射、error（分類結果）＝錯誤率、layer＝層、feature map＝特徵圖、dataset＝資料集、overfitting＝過擬合、ensemble＝集成、iteration＝迭代；模型、資料集名稱與常見縮寫保留英文。Table＝表、Fig.＝圖、Eqn.＝式、Sec.＝節；圖說與表名寫成「圖 1. …」「表 1. …」。
6. 否定、程度與推測語氣照原文，不加重也不減輕（not overly deep＝不算太深，不是「不夠深」；every few layers＝每幾層，不是「每隔幾層」；may／should be easier 不可寫成「絕對」「一定」）。
{ref}{fix}只輸出 JSON 物件：{{"id": "譯文", ...}}
<要翻的段落>
{js}
</要翻的段落>"""

LABEL_PROMPT = """下列是論文《{title}》的圖與表格裡的短標籤（座標軸、圖例、欄名）。翻成台灣繁體中文，會以同樣字級放回原位，所以要短。
一般詞語要翻（training error (%)→訓練錯誤率 (%)、iter. (1e4)→迭代 (1e4)、method→方法、20-layer→20 層、
output size→輸出大小、image→影像、plain→一般網路、residual→殘差網路、filters→濾波器、val→驗證集、our single model (X)→我們的單一模型 (X)、+box refinement→+邊界框精修）；
模型與資料集名稱（ResNet、VGG-16、COCO）、文獻編號、層的規格（3x3 conv, 64、fc 1000、pool, /2）、類別縮寫、網址、人名、純符號一律原樣回傳。用詞與正文一致。
只輸出 JSON 物件：{{"原字串": "譯文", ...}}，每個輸入都要有一筆。
{js}"""


def _json(text: str) -> dict:
    return json.loads(re.search(r"\{.*\}", text, re.S).group(0))


def _load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _save(p: Path, d: dict) -> None:
    """先寫暫存檔再換上（0.74.0）：dict.json 是可續跑的成果，寫到一半被中斷不可弄壞它。"""
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=0), encoding="utf-8")
    os.replace(tmp, p)


def translate(work: Path, segs: dict[str, str], title: str, ref: str, ask, rounds: int = 4) -> list[str]:
    """翻 segs 裡的正文、標題、圖說；圖表短標籤（fallback_line）與參考文獻留原文。回傳仍有問題的段落。"""
    from concurrent.futures import ThreadPoolExecutor
    f = work / "dict.json"
    done = _load(f)
    for k, lab in segs.items():
        if lab == "fallback_line" or is_reference(k) or "@" in k and len(k) < 300 or not re.search(r"[A-Za-z]{3,}", TOKEN.sub("", k)):
            done.setdefault(k, k)
    # 已在 dict.json 的不重翻（含人工改過的）；只有這次新翻的才檢查重試
    todo = [k for k in segs if k not in done]
    lock = threading.Lock()
    ref = f"7. 用詞與句意以下面「已核對譯文」為準（不要帶入它多出來的說明）。\n<已核對譯文>\n{ref}\n</已核對譯文>\n" if ref else ""
    new: dict[str, str] = {}
    for rd in range(rounds):
        left = [i for i, k in enumerate(todo) if k not in new or problems(k, new[k])]
        if not left:
            break
        print(f"[版面翻譯] 第 {rd + 1} 輪，待翻 {len(left)} 段", flush=True)

        def job(ids: list[int]) -> None:
            bad = [f"{i}：{'；'.join(problems(todo[i], new[todo[i]]))}；上次譯文：{new[todo[i]]}" for i in ids if todo[i] in new]
            fix = "<上次的問題，這次要修正>\n" + "\n".join(bad) + "\n</上次的問題>\n" if bad else ""
            got = ask(PROMPT.format(title=title, ref=ref, fix=fix, js=json.dumps({str(i): todo[i] for i in ids}, ensure_ascii=False, indent=1)))
            if not got:
                return
            try:
                o = _json(got)
            except (ValueError, AttributeError):
                return
            with lock:
                for i in ids:
                    if isinstance(o.get(str(i)), str):
                        new[todo[i]] = o[str(i)]
                _save(f, {**done, **{k: v for k, v in new.items() if not problems(k, v)}})
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(job, [left[i:i + 12] for i in range(0, len(left), 12)]))
    _save(f, {**done, **{k: v for k, v in new.items() if not problems(k, v)}})
    return [k for k in todo if k not in new or problems(k, new[k])]


# ---------- 圖表短標籤：原位替換 ----------
def text_groups(page) -> list[dict]:
    """同一基線、間距小於 0.6 字高的字併成一串（表格一格一串）；直排文字一行一串。"""
    runs, out = [], []
    for bi, b in enumerate(page.get_text("rawdict")["blocks"]):
        for ln in b.get("lines", []):
            ch = [(c, s) for s in ln["spans"] for c in s["chars"]]
            if abs(ln["dir"][0] - 1) < 0.01:
                runs += [(c["origin"][1], c["bbox"][0], c["bbox"][2], c, s, bi) for c, s in ch if c["c"].strip()]
            elif abs(ln["dir"][0]) < 0.01 and ch:
                out.append({"text": "".join(c["c"] for c, _ in ch).strip(), "bbox": ln["bbox"], "size": ch[0][1]["size"], "origin": ch[0][0]["origin"],
                            "color": ch[0][1]["color"], "rot": 90 if ln["dir"][1] < 0 else 270, "chars": [c for c, _ in ch if c["c"].strip()], "block": bi})
    runs.sort(key=lambda r: (round(r[0]), r[1]))
    groups: list[list] = []
    for r in runs:
        g = groups[-1] if groups else None
        if g and abs(g[-1][0] - r[0]) < 1.2 and -1 < r[1] - g[-1][2] < 0.6 * max(r[4]["size"], 5):
            g.append(r)
        else:
            groups.append([r])
    lig = str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff"})
    for g in groups:
        t, px = "", None
        for r in g:
            t += (" " if px is not None and r[1] - px > 0.13 * r[4]["size"] else "") + r[3]["c"]
            px = r[2]
        bb = [min(r[3]["bbox"][0] for r in g), min(r[3]["bbox"][1] for r in g), max(r[3]["bbox"][2] for r in g), max(r[3]["bbox"][3] for r in g)]
        out.append({"text": t.translate(lig), "bbox": bb, "size": max(r[4]["size"] for r in g), "origin": g[0][3]["origin"], "color": g[0][4]["color"],
                    "rot": 0, "chars": [r[3] for r in g], "block": g[0][5]})
    return out


def is_reference_page(page) -> bool:
    """整頁幾乎都是英文長文＝參考文獻頁：英文逗號與短字串都保留。"""
    gs = [g["text"] for g in text_groups(page)]
    en = sum(len(t) for t in gs if not re.search(f"[{CJK}]", t))
    return en > 2000 and en > 0.8 * sum(map(len, gs))


def label_candidates(doc) -> list[str]:
    """放回正文後還留著的英文短字串＝圖表標籤。長英文區塊（參考文獻、作者欄）不算。"""
    out: dict[str, None] = {}
    for page in doc:
        if is_reference_page(page):
            continue
        latin = {i for i, b in enumerate(page.get_text("rawdict")["blocks"])
                 if (n := sum(len(s["chars"]) for ln in b.get("lines", []) for s in ln["spans"])) > 150
                 and not any(re.match(f"[{CJK}]", c["c"]) for ln in b["lines"] for s in ln["spans"] for c in s["chars"])
                 and n / max(1, len(b["lines"])) > 30}
        for g in text_groups(page):
            if g["block"] not in latin and len(g["text"]) < 45 and re.search(r"[A-Za-z]{3,}", g["text"]) and not re.search(f"[{CJK}]|@|https?:|arXiv", g["text"]):
                out[g["text"]] = None
    return list(out)


def strike_rect(g: dict) -> tuple[float, float, float, float]:
    """刪字用的細帶：只取字身中段。圖說常緊貼標籤（ResNet 圖 6 相距 0.02pt），框整個字會把圖說的字一起刪掉（2026-12-21 實測少了 20 幾個字）。"""
    (x0, y0, x1, y1), (ox, oy), sz = g["bbox"], g["origin"], g["size"]
    if g["rot"] == 90:
        return ox - sz * 0.5, y0 + 0.2, ox - sz * 0.3, y1 - 0.2
    if g["rot"] == 270:
        return ox + sz * 0.3, y0 + 0.2, ox + sz * 0.5, y1 - 0.2
    return x0 + 0.2, oy - sz * 0.5, x1 - 0.2, oy - sz * 0.3


def stray_commas(groups: list[dict]) -> list[dict]:
    """引用標記帶著原文的英文逗號（「[16], 訓練」）：後面接中文，或在串尾且前面是 ] → 刪掉。"""
    out = []
    for g in groups:
        cs = g["chars"]
        for i, c in enumerate(cs):
            if c["c"] == "," and not g["rot"]:
                nx, pv = cs[i + 1]["c"] if i + 1 < len(cs) else "", cs[i - 1]["c"] if i else ""
                if (nx and re.match(f"[{CJK}]", nx)) or (not nx and pv == "]"):
                    out.append(c)
    return out


def finish(src: Path, rendered: Path, out: Path, labels: dict[str, str]) -> list[str]:
    """替換短標籤、刪殘留逗號、蓋掉 LaTeX 畫線底線的殘跡；每頁逐字比對，除了指定要換的字，其他一個都不能少。回傳問題清單。"""
    import pymupdf as pm
    fonts = Path.home() / ".cache" / "babeldoc" / "fonts" / "SourceHanSerifTW-Regular.ttf"
    font = pm.Font(fontfile=str(fonts))
    d, o0 = pm.open(rendered), pm.open(src)
    issues: list[str] = []
    n_lab = 0
    for pn, page in enumerate(d):
        count = lambda: collections.Counter(c["c"] for b in page.get_text("rawdict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"] for c in s["chars"] if c["c"].strip())
        before, groups = count(), text_groups(page)
        todo = [g for g in groups if labels.get(g["text"], g["text"]) != g["text"]]
        has_cjk = any(re.search(f"[{CJK}]", g["text"]) for g in groups)
        old = text_groups(o0[pn])
        commas = stray_commas(groups) if has_cjk and not is_reference_page(page) else []
        left_of = lambda gs, r: any(abs(c["bbox"][2] - r.x0) < 1.2 and -3 <= r.y0 - c["origin"][1] < 3 for g in gs for c in g["chars"])
        rules = [g["rect"] for g in page.get_drawings() if 1 < g["rect"].width < 5 and g["rect"].height < 1.2]
        for r in rules:  # conv5_1 的底線是畫線：原文左邊緊接著字、譯文已經沒有字 → 殘跡
            if left_of(old, r) and not left_of(groups, r):
                page.draw_rect(r + (-0.6, -0.8, 0.6, 0.8), color=None, fill=(1, 1, 1))
        for g in todo:
            page.add_redact_annot(pm.Rect(strike_rect(g)), fill=False)
        for c in commas:
            q = pm.Rect(c["bbox"])
            page.add_redact_annot(pm.Rect(q.x0 + 0.3, q.y0 + q.height * 0.45, q.x1 - 0.3, q.y1 - q.height * 0.1), fill=False)
        if todo or commas:
            page.apply_redactions(images=pm.PDF_REDACT_IMAGE_NONE, graphics=pm.PDF_REDACT_LINE_ART_NONE)
        want = collections.Counter({",": len(commas)}) if commas else collections.Counter()
        for g in todo:
            want.update(c["c"] for c in g["chars"])
        gone = before - count()
        if gone != want:
            issues.append(f"p{pn + 1} 刪字不符：多刪 {dict(gone - want)}、少刪 {dict(want - gone)}")
        for g in todo:
            zh, sz = labels[g["text"]].replace("’", "'"), g["size"]  # ’ 在中文字型是全形
            x0, y0, x1, y1 = g["bbox"]
            length = (y1 - y0) if g["rot"] else (x1 - x0)
            lim, fs = length * (0.97 if length > 45 else 1.15 if length > 12 else 1.6), sz * 0.96
            if (w := font.text_length(zh, fs)) > lim:
                fs = max(fs * lim / w, sz * 0.72)
            w = font.text_length(zh, fs)
            kw = dict(fontsize=fs, fontfile=str(fonts), fontname="zhr", color=[((g["color"] >> k) & 255) / 255 for k in (16, 8, 0)])
            if g["rot"]:
                mid = (y0 + y1) / 2 + (w / 2 if g["rot"] == 90 else -w / 2)
                page.insert_text((g["origin"][0], mid), zh, rotate=g["rot"], **kw)
            else:
                # 同一欄有其他字從同一個 x 開始＝靠左欄；否則以原標籤的中心對齊
                same = sum(1 for h in groups if h is not g and not h["rot"] and abs(h["bbox"][0] - x0) < 1.0 and abs(h["origin"][1] - g["origin"][1]) < 60)
                page.insert_text((x0 if same >= 2 and length > 30 else (x0 + x1) / 2 - w / 2, g["origin"][1]), zh, **kw)
            n_lab += 1
    d.subset_fonts()
    d.save(out, garbage=4, deflate=True)
    print(f"[版面] 圖表標籤 {n_lab} 處")
    return issues


def split_words(lines: list[str], vocab: set[str]) -> list[str]:
    """英文單字被拆到兩行（「I／mageNet」）：行尾＋下一行行首合起來是原文的字，而行尾那半本身不是。"""
    out = []
    for x, y in zip(lines, lines[1:]):
        m, k = re.search(r"([A-Za-z]+)$", x.strip()), re.match(r"([a-z][A-Za-z]*)", y.strip())
        if m and k and m[1] + k[1] in vocab and m[1] not in vocab:
            out.append(f"{m[1]}／{k[1]}")
    return out


def lost_formulas(src: str, zh: str) -> list[str]:
    """括號裡的公式片段與引用編號，原文有、譯文沒有：BabelDOC 曾把 F(x, {W}) 的逗號弄丟。含 3 個字母以上英文字的括號是一般文字，不比。"""
    norm = lambda s: re.sub(r"\s+", "", s.translate(str.maketrans("（），：", "(),:")))
    a, b = norm(src), norm(zh)
    # 比次數不比有無：獨立公式行還有一個完整的，行內少兩個就看不出來（2026-12-22 實測漏抓）
    pat = re.compile(r"\([^()\u4e00-\u9fff]{1,25}\)|\[\d+(?:,\d+)*\]")
    count = lambda t: collections.Counter(f for f in pat.findall(t) if not re.search(r"[A-Za-z]{3,}", f))
    return [f"{f}×{n}" for f, n in sorted((count(a) - count(b)).items())]


def verify(src: Path, out: Path) -> list[str]:
    """頁數與尺寸、原文小數是否都在、公式與引用、英文拆字、行尾落單的左括號。"""
    import pymupdf as pm
    a, b = pm.open(src), pm.open(out)
    issues = []
    if len(a) != len(b) or any(x.rect != y.rect for x, y in zip(a, b)):
        issues.append("頁數或頁面尺寸和原文不同")
    s, z = "".join(p.get_text() for p in a), re.sub(r"\s", "", "".join(p.get_text() for p in b))
    miss = [n for n in sorted(set(re.findall(r"(?<![\d.])\d+\.\d+(?![\d.])", s))) if n not in z]
    if miss:
        issues.append(f"原文小數沒出現在譯文（million／billion 換算成萬／億的屬正常，其餘要查）：{miss}")
    body = [i for i in range(len(b)) if not is_reference_page(b[i])]
    if lost := lost_formulas("\n".join(a[i].get_text() for i in body), "\n".join(b[i].get_text() for i in body)):
        issues.append(f"公式或引用編號比原文少（×後面是少幾處；合併引用、改寫造成的屬正常，其餘要查）：{lost}")
    vocab = set(re.findall(r"[A-Za-z]{2,}", re.sub(r"-\n", "", s)))
    for i in body:
        for blk in b[i].get_text("dict")["blocks"]:
            for w in split_words(["".join(sp["text"] for sp in ln["spans"]) for ln in blk.get("lines", [])], vocab):
                issues.append(f"p{i + 1} 英文單字被拆成兩行：{w}（改短或改長那一句再跑一次）")
    for i, p in enumerate(b):
        ls = sorted((g for g in text_groups(p) if not g["rot"] and re.search(f"[{CJK}]", g["text"])), key=lambda g: (g["bbox"][0] > p.rect.width / 2, g["origin"][1]))
        for x, y in zip(ls, ls[1:]):
            if 0 < y["origin"][1] - x["origin"][1] < 22 and len(x["text"]) > 8 and re.search(r"[（「(]$", x["text"]):
                issues.append(f"p{i + 1} 左括號落在行尾：…{x['text'][-14:]} ⏎ {y['text'][:10]}（改 dict.json 那一段的措辭再跑一次）")
    return issues


# ---------- 逐段英中對照 ----------
def _key(k: str, v: str) -> str:
    return hashlib.sha256(f"{k}\0{v}".encode()).hexdigest()[:16]


def write_review(work: Path, table: dict[str, str], page_text: str) -> int:
    """把還沒核對過的段落依閱讀順序寫成 review.md，回傳段數。核對過又改了譯文的段落會重新列出來。"""
    seen = set(_load(work / "reviewed.json"))
    flat = re.sub(r"\W", "", page_text)

    def pos(k: str) -> int:
        i = flat.find(re.sub(r"\W", "", max(TOKEN.split(k), key=len))[:30])
        return i if i >= 0 else len(flat)
    left = sorted((k for k, v in table.items() if v != k and _key(k, v) not in seen), key=pos)
    plain = lambda s: re.sub(r"</?style[^>]*>", "*", s)
    head = "# 逐段英中對照（還沒核對的段落）\n\n整份讀完：意思、否定與程度、語氣輕重、跨欄句子接得起來、術語一致、公式標記的位置。要改就改 dict.json 再跑一次；讀完跑 `doctrans.py layout --reviewed`。\n"
    (work / "review.md").write_text(head + "".join(f"\n[{i}] {plain(k)}\n→ {plain(table[k])}\n" for i, k in enumerate(left)), encoding="utf-8")
    return len(left)


def mark_reviewed(root: Path) -> int:
    work = root / "layout"
    table = _load(work / "dict.json")
    if not table:
        print(f"找不到 {work / 'dict.json'}，先跑 `doctrans.py layout <PDF>`")
        return 2
    _save(work / "reviewed.json", {_key(k, v): 1 for k, v in table.items() if v != k})
    print("[版面] 已標記目前的譯文都逐段核對過；之後改過的段落會再列進 review.md")
    return 0


def run(pdf: Path, root: Path, out: Path | None = None) -> int:
    from doctrans_lib import common
    if not babeldoc_exe().exists():
        print(f"沒有 BabelDOC（保留版面用，AGPL-3.0，裝在獨立環境 {venv_dir()}）：先跑 `doctrans.py layout --install`")
        return 2
    import pymupdf as pm
    work = root / "layout"
    work.mkdir(parents=True, exist_ok=True)
    segs = _load(work / "segs.json")
    if not segs:
        print("[版面] 拆段落（第一次會下載字型與版面模型約 330 MB）", flush=True)
        _, segs = babeldoc(pdf, work / "pass1", {})
        _save(work / "segs.json", segs)
    with pm.open(pdf) as d:
        title = next((k for k, lab in segs.items() if lab == "title" and len(k.split()) >= 3), "") or d.metadata.get("title") or pdf.stem
    title = TOKEN.sub("", title)
    ref = "\n".join(p.read_text(encoding="utf-8") for p in sorted((root / "chunks").glob("[0-9]*.md"))) if (root / "chunks").exists() else ""
    ref = re.sub(r"(?m)^\[\d+\] .*$|^\s*> .*$", "", ref)

    def ask(prompt: str, kind: str = "deep") -> str | None:
        r = common.ask(common.make_pool(log=lambda *a, **k: None), kind, prompt, log=lambda *a, **k: None)
        return r[0] if r else None
    left = translate(work, segs, title, ref, ask)
    if left:
        print(f"[版面] 還有 {len(left)} 段沒翻好（額度用完或檢查沒過），已翻的都存在 {work / 'dict.json'}，稍後重跑同一個指令會接著做：")
        for k in left[:5]:
            print("  -", k[:80])
        return 3
    table = _load(work / "dict.json")
    print("[版面] 放回原版面", flush=True)
    rendered, _ = babeldoc(pdf, work / "pass2", {k: v for k, v in table.items() if v != k})
    labels = _load(work / "labels.json")
    with pm.open(rendered) as d:
        cand = [t for t in label_candidates(d) if t not in labels]
    if cand:
        print(f"[版面] 翻圖表標籤 {len(cand)} 個", flush=True)
        got = ask(LABEL_PROMPT.format(title=title, js=json.dumps(cand, ensure_ascii=False)), "figure")  # 短標籤用額度多的輕量模型，不等高等模型
        try:
            o = _json(got or "")
        except (ValueError, AttributeError):  # 沒回應，或回的不是 JSON（0.74.0：原本直接丟錯中斷）
            print("[版面] 圖表標籤還沒翻好（額度用完或模型回的格式不對），稍後重跑同一個指令會接著做")
            return 3
        labels.update({t: o[t] if isinstance(o.get(t), str) and numbers(t) <= numbers(o[t]) else t for t in cand})
        _save(work / "labels.json", labels)
    out = out or root / f"{pdf.stem}_繁中_原版面.pdf"
    issues = finish(pdf, rendered, out, labels) + verify(pdf, out)
    for x in issues:
        print("[檢查]", x)
    with pm.open(pdf) as d:
        n = write_review(work, table, "".join(p.get_text() for p in d))
    if n:
        print(f"[版面] ⚠ 還有 {n} 段沒有逐段核對意思：程式檢查不出譯錯，整份讀完 {work / 'review.md'} 才算完成（讀完跑 `doctrans.py layout --reviewed`）")
    print(f"[版面] 完成：{out}（{'沒有問題' if not issues else str(len(issues)) + ' 項要看'}；改 {work} 的 dict.json／labels.json 再跑可修正）")
    return 0
