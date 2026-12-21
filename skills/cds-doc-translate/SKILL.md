---
name: cds-doc-translate
description: 使用者要把英文 PDF（規格書、datasheet、技術手冊、學術論文）翻成繁體中文，且要「依上下文整理語意」而非直譯、排版接近原書時使用：跑 tools/doctrans.py（Gemini 免費方案）。
---

# cds-doc-translate：規格書繁中語意整理版

腳本：`py -3 ~/.claude/claude-dev-system/tools/doctrans.py`（Windows 用 Bash 工具；macOS／Linux 用 `python3`）。
相依（選用）：`pip install "markitdown[pdf]" pymupdf markdown`；Chrome 或 Edge（印 PDF）。金鑰：`GEMINI_API_KEY` 或 local.json 的 `keys.gemini`。

## 為什麼不用現成工具、為什麼不由 Claude 直接翻

- PDFMathTranslate／沉浸式翻譯：排版完全一樣，但逐區塊翻、看不到前後文、不能加說明 → 達不到「整理語意」。
- Claude 親自翻 90 頁規格書約 30～50 萬 token（推測），會吃光使用者額度；Gemini 免費方案做翻譯，Claude 只負責流程、排版、抽查。
- 免費額度（2026-12-04 使用者帳號 Rate limit 頁）：gemini-4-hydrogen 每天 20 次（品質最好，深度整理優先）；3.8／3.6 Flash 每天 20 次且常 503；3.5／3.1 Flash-Lite 每天 500 次（大量備援）；RPD 太平洋時間午夜重置（台灣約下午 4 點）。免費方案內容會被 Google 用來改善產品，機密文件不要送。
- 模型與金鑰（0.48.0）：模型不寫死，`tools/gemini_pool.py` 依當下價格頁與每把金鑰的模型列表排序（免費能用的最高等先；圖中標籤先用 Flash-Lite），每個模型先試遍所有 `gemini` 金鑰才降一級；額度以 Google 專案計算，同一專案的多把金鑰共用額度。`py -3 ~/.claude/claude-dev-system/tools/gemini_pool.py status` 看順序與哪把金鑰冷卻到幾點；`doctrans.json` 寫 `models` 可手動指定順序。

## 依文件類型再讀一份（只讀符合的那份，另一份不讀）

- **學術論文**（有 Abstract 與 References）→ 同資料夾 `papers.md`：**預設用 `layout` 保留原版面**，不走下面的重新排版流程。
- **規格書／datasheet／手冊** → 同資料夾 `datasheets.md`：各廠牌章節、圖說、頁首頁尾格式與限制。

## 流程（在成果資料夾執行）

0. **先跑 `doctrans.py check`**（新電腦第一次必跑）：缺套件就照它給的指令裝（或 `install.py update --with-devtools`）；缺 Gemini 金鑰要請使用者自己到 AI Studio 建（金鑰不可貼在對話裡），再 `install.py web --key gemini=…`；全部 ✅ 才往下。
1. `doctrans.py init <PDF> --subtitle "中文副標" --copyright "© …" --product "廠牌 型號（一句產品說明）"`：markitdown 轉文字（強制 UTF-8）、依「N.0 章名」自動分區（暫存器／電氣／時序／封裝／附錄＝table，其餘＝deep），寫 `doctrans.json`。**先看 regions 與 title 對不對**。
2. `plan` 看分段 → `run`（背景跑；全部模型 503 會等 2 分鐘重試，429 額度用完就停，隔天再 run 續做）。
3. `figures`：擷取每張圖、圖中英文標籤中文化（訊號名保留）。**看幾張圖的總覽**，術語錯的寫進 `doctrans.json` 的 `fig_fixes`（labels／titles／words）後重跑 `figures`。
4. `review`：Gemini 逐段語意審閱，唯一可對上且**不改動數字**的修正才自動套用；`review/applied.md` 的「⚠ 未套用」要逐條**對原書頁面**決定——審閱模型也會錯（2026-12-07 實測：6 筆待人工有 5 筆是誤報或編造數值，自動套用的也有 1 筆把 30-16 改成 15-16）。
5. `verify`：比對數字、單位、十六進位、暫存器（含範圍）、章節、識別名稱；`verify_report.md` 每項要看原文確認是寫法不同、原文筆誤，還是真錯。
6. `pdf`：仿原書版面輸出；**`[核對] 表格儲存格遺失` 必須是 0**，`未放入的圖` 必須是「無」。
7. 交付前：並排看原書與譯文至少一頁最複雜的表（暫存器表）；告訴使用者頁數差異的原因（法律聲明、銷售據點、空白頁、目錄不翻）。

## 這套流程已內建的經驗（KSZ8863，2026-12-03～04）

- 提示詞第 9～11 條：圖只輸出 `[[FIG X-Y]]` 標記（Gemini 會自己把流程圖轉寫成 ASCII）；表名獨立一行「**表 X-Y：…**」、表頭中文、刪空白欄（否則表號消失、預設值錯位）；原文筆誤要加譯註不可默默改（例：SDC_MDC→SCL_MDC、KSZ8873→KSZ8863）。
- 排版：表名在表格第一列或沒空行 → 整欄或整張表消失（fix_tables）；LaTeX `\_`、`\sim`、`$|x|$` 切錯欄（clean_latex 在 fix_tables 前）；分組列橫跨整列。
- 檢查兩道都要：verify 抓到「175-186 寫成 17-186」；只有 review 抓得到「Tray 譯成管裝」這類數字沒變的意思錯。bit 與 byte 分開比對。
- 回答使用者「內容都正確嗎」時照實說：自動比對只保證數字／編號，語意要靠審閱，設計時用到的章節對照原文。
