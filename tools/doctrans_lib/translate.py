"""分段送 Gemini 做「台灣繁中語意整理」翻譯（不是直譯）；已完成的段跳過，可中斷續跑；redo 可指定段落換模型重翻。"""
from __future__ import annotations

import re
import time

from .common import Doc, ask, make_pool

# 規則 9～11 是 2026-12-04 KSZ8863 實測後補的：Gemini 會自己把圖轉寫成文字、把表名塞進表格第一列或留英文表頭、默默更正原文筆誤。
PROMPT = """你是資深硬體工程師兼技術譯者。以下是 {product} 規格書的一段英文原文（由 PDF 轉出的純文字，表格欄位可能錯位、符號可能亂碼）。
目前段落屬於：{region}

請產出「台灣繁體中文的語意整理版」，不是逐句直譯：
1. 依上下文理解真正意思，改寫成台灣工程師讀起來自然的中文；不要保留英文語序與被動句。
2. 專有名詞用台灣業界慣用說法；常見縮寫（PHY、MAC、MII、SPI、I2C、VLAN、EEPROM…）保留原文。同一名詞全文一致：port＝埠、register＝暫存器、default＝預設值、reserved＝保留、strapping＝開機腳位設定、byte＝位元組、bit＝位元（兩者不可混用）。
3. 數字、單位、腳位名稱與編號、暫存器位址與位元、時序參數一律照原文，不可改動、不可湊數；PDF 亂碼符號依上下文修正（例如 k� → kΩ）。
4. 原文表格重建為 Markdown 表格；欄位錯位時依上下文對齊，看不出來就照原順序列出並註明「（原文表格格式不清，請對照原文）」。
5. 對容易誤解或原文寫得隱晦的地方，在該段後加一行「> 說明：…」用白話補充實際影響；只根據原文推論，不可編造規格。
6. 標題保留章節編號，用 Markdown 標題（例如「## 3.1 實體層收發器（Physical Layer Transceiver）」），首次出現的重要名詞可附英文原文。
7. 目錄頁、頁尾、版權宣告、銷售據點等純排版內容可精簡；不要輸出開場白或結語，只輸出整理後的 Markdown。
8. 不可使用 LaTeX 或 $…$ 數學語法；符號直接用 Unicode（例如 I²C、-40°C、±5%、kΩ、µs、V_DDIO 寫成 VDDIO）。
9. 原文中的圖（圖說如「FIGURE 3-1:」「Figure 7-1.」「Figure 12.」，以及其後由圖轉出的零散文字、時序標籤、方塊名稱、軸刻度）不要翻譯、不要轉寫成文字或 ASCII 圖、不要加說明；在圖說原位置只輸出獨立一行標記，圖號照原文，例如 `[[FIG 3-4]]` 或 `[[FIG 12]]`（真圖會另外放回）。原文裡已經有的 `[[FIG P36-1]]` 這類標記（沒有圖說的圖，標記前一行是圖的標題）：標題照常翻成一行，標記原樣保留在原位置。內文提到「如圖 3-4 所示」照常翻譯。
10. 原文表格（表名如「TABLE 4-1:」「Table 6-1.」「Table 5.」）：表名獨立一行寫成「**表 X：中文表名**」（X＝原文表號，例如 表 6-1、表 5）放在表格正上方、前後空一行（表號不可省略）；表頭一律翻成中文（Bit＝位元、Name＝名稱、Description＝說明、Default＝預設值、Offset＝偏移位址）；刪掉 PDF 轉出的空白欄，每列欄數必須與表頭相同。只有第一格有字的分組列（例如「Register 0 (0x00): Chip ID」）照樣保留成一列。
11. 原文疑似筆誤（腳位名稱、型號、數字前後不一致）不可默默改掉：照原文寫，並加「（譯註：原文寫…，依…應為…）」說明根據。

原文如下：
<<<
{text}
>>>"""


# 學術論文（doctrans.json 的 doc_type＝paper，init 依「Abstract＋References」判定）：角色、術語表、參考文獻的處理和規格書不同。
# 2026-12-21 He et al. 2016 用規格書版翻譯：error 譯成「誤差」31 次、「錯誤率」25 次，出現大陸用語「數據集」，參考文獻清單整段被省略。
PAPER_RULES = {
    "你是資深硬體工程師兼技術譯者。以下是 {product} 規格書的一段英文原文": "你是深度學習研究者兼學術譯者。以下是論文《{product}》的一段英文原文",
    "2. 專有名詞用台灣業界慣用說法；常見縮寫（PHY、MAC、MII、SPI、I2C、VLAN、EEPROM…）保留原文。同一名詞全文一致：port＝埠、register＝暫存器、default＝預設值、reserved＝保留、strapping＝開機腳位設定、byte＝位元組、bit＝位元（兩者不可混用）。":
        "2. 專有名詞用台灣學界慣用說法，首次出現附英文；常見縮寫（CNN、SGD、BN、ReLU、FLOPs、mAP、VGG）保留原文。同一名詞全文一致：residual＝殘差、shortcut connection＝捷徑連接、identity mapping＝恆等映射、plain network＝一般網路（plain）、degradation＝退化、error（分類結果）＝錯誤率、training／test error＝訓練／測試錯誤率、layer＝層、block＝區塊、bottleneck＝瓶頸、projection＝投影、feature map＝特徵圖、dataset＝資料集（不可寫「數據集」）。",
    "3. 數字、單位、腳位名稱與編號、暫存器位址與位元、時序參數一律照原文": "3. 數字、單位、公式符號、表格數值、引用編號（[13]、[41, 44]）一律照原文",
    "7. 目錄頁、頁尾、版權宣告、銷售據點等純排版內容可精簡；": "7. 頁尾、頁碼等純排版內容可省略；只有這段原文裡真的出現參考文獻清單（References 標題與其後的編號條目）時，才照原文英文列出、不翻譯，標題寫成「## 參考文獻（References）」；原文段落沒有清單就不可自行補上（Gemini 曾在三段內文後憑記憶附上引用的文獻，2026-12-21）；",
}


def prompt_for(doc: Doc, c: dict) -> str:
    tpl = PROMPT
    if doc.cfg.get("doc_type") == "paper":
        for k, v in PAPER_RULES.items():
            assert k in tpl, k  # 規格書版提示詞改了措辭就要同步改這裡
            tpl = tpl.replace(k, v)
    return tpl.format(product=doc.cfg.get("product") or doc.cfg.get("title", "晶片"), region=c["region"], text=c["text"])


def write_chunk(doc: Doc, c: dict, model: str, text: str) -> None:
    (doc.chunks / f"{c['id']}.md").write_text(f"<!-- {c['id']} {c['region']} 第{c['part']}段 model={model} -->\n\n{text}\n", encoding="utf-8")


def run(doc: Doc, limit: int | None = None, rounds: int = 10) -> int:
    """翻譯尚未完成的段；模型過載（503）時等 2 分鐘重試整輪（最多 rounds 輪）；所有金鑰的候選模型當日額度都用完就停，
    隔天（太平洋時間午夜重置）再跑。冷卻紀錄存在 state/keypool.json，下次跑會直接跳過已用完的金鑰／模型。"""
    log = lambda s: print(s, flush=True)  # noqa: E731
    pool = make_pool(log)
    if doc.cfg.get("fig_uncaptioned") and not (doc.figs / "figs.json").exists():
        from . import figures  # 沒圖說的圖要先找出來，原文才會帶 [[FIG P…]] 標記（scan 不呼叫 API）
        figures.scan(doc)
    for r in range(rounds):
        pool.busy.clear()
        done = 0
        stuck = None
        for c in doc.build_chunks():
            if (doc.chunks / f"{c['id']}.md").exists():
                continue
            if limit is not None and done >= limit:
                break
            res = ask(pool, c["kind"], prompt_for(doc, c), doc.models(c["kind"]), log=log)
            if not res:
                stuck = c
                break
            write_chunk(doc, c, res[1], res[0])
            print(f"[完成] {c['id']} {c['region']} 第{c['part']}段 model={res[1]}", flush=True)
            done += 1
            time.sleep(13)
        if not stuck:
            left = sum(1 for c in doc.build_chunks() if not (doc.chunks / f"{c['id']}.md").exists())
            print(f"[結束] 剩 {left} 段", flush=True)
            return 0
        if not pool.busy:
            print(f"[停止] {stuck['id']} 所有金鑰的候選模型今天額度都用完，太平洋時間午夜重置後再跑 run"
                  "（`py -3 tools/gemini_pool.py status` 看各金鑰冷卻到幾點）", flush=True)
            return 3
        print(f"[等待] 模型忙碌，第 {r + 1}/{rounds} 輪，120s 後重試", flush=True)
        time.sleep(120)
    return 3


def redo(doc: Doc, ids: list[str], model: str | None) -> int:
    """指定段落重翻；舊檔備份到 chunks/bak/NNN.<舊模型>.md。"""
    log = lambda s: print(s, flush=True)  # noqa: E731
    pool = make_pool(log)
    (doc.chunks / "bak").mkdir(exist_ok=True)
    chunks = {c["id"]: c for c in doc.build_chunks()}
    bad = 0
    for i in ids:
        c = chunks[i]
        res = ask(pool, c["kind"], prompt_for(doc, c), [model] if model else doc.models(c["kind"]), log=log)
        if not res:
            print(f"[失敗] {i} 保留原譯文", flush=True)
            bad += 1
            continue
        f = doc.chunks / f"{i}.md"
        if f.exists():
            old = f.read_text(encoding="utf-8")
            m = re.search(r"model=(\S+)", old)
            (doc.chunks / "bak" / f"{i}.{m.group(1) if m else 'old'}.md").write_text(old, encoding="utf-8")
        write_chunk(doc, c, res[1], res[0])
        print(f"[重翻] {i} model={res[1]}", flush=True)
        time.sleep(13)
    return 3 if bad else 0
