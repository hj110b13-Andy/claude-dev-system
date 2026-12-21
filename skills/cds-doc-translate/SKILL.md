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

## 學術論文（2026-12-21 實測 He et al. 2016 ResNet，arXiv:1512.03385，CVPR 雙欄 12 頁）

- `init` 看到獨立一行的「Abstract」與「References」就判定是論文，在 `doctrans.json` 寫 `doc_type: "paper"`：正文改用論文版提示詞（學術譯者角色、術語表 residual＝殘差、shortcut＝捷徑連接、error＝錯誤率、dataset＝資料集；引用編號照原文；只有原文段落真的有參考文獻清單才照英文列出），圖標籤改用論文版（座標軸、圖例要翻，模型名稱與層規格保留）。
- **雙欄論文不能用 markitdown**：左右欄逐行交錯、單字間空格不見、被誤判成表格（「1.Introduction unsurprising) and then degrades」）。`init` 遇到「雙欄＋論文」改用 `doctrans_lib/columns.py` 依欄位擷取（同頁以跨欄區塊為界、先左欄後右欄；粗體短標題自成一段；連字 ﬁ→fi）。雙欄**規格書**（ADI ADXL345）仍用 markitdown，暫存器表要靠它的表格結構。
- 首頁標題：arXiv 左側直排浮水印字比標題大 → 只看水平文字；標題 4 個字以上、第一個字沒數字 → 整行當標題，不換成圖裡像型號的字（「CIFAR-10」）。
- 名作論文 Gemini 認得原文：亂掉的擷取文字也能翻得通順（靠記憶），偶爾回 `finishReason=RECITATION`（工具自動換下一個模型）。**譯文通順不代表擷取正確**，`init` 後先看 `source/source_en.md` 是不是依閱讀順序。
- 提示詞實測過的坑：規格書版讓 error 譯成「誤差」31 次、「錯誤率」25 次、出現「數據集」；寫「參考文獻保留原文」後 Gemini 在三段內文後憑記憶附上引用文獻（已改成「原文段落沒有清單就不可自行補上」）。同一詞多種譯法（COCO segmentation 譯成「分割／實例分割／影像分割」）要全文搜尋統一，審閱模型也會自己加修飾語（「語意分割」→「實例分割」），以原文為準。
- 圖：直排軸名（「training error (%)」）照原方向翻；刻度數字不和旁邊或上下的軸名併成一個標籤；輸出圖片時那一邊緊貼圖說就不多留邊界（圖 6 圖說距圖下緣 0.02pt）。flash-lite 譯圖標籤前後不一致（同一份兩次結果不同），固定用詞寫進 `fig_fixes.labels`。
- verify 偏規格書（單位、十六進位、暫存器）：論文另外比對原文所有小數是否都在譯文（221 種全在；「1.28 million」→「128 萬」要人工認）。額度用完時後段只能由 flash-lite 審閱、回報「0 問題」不可盡信，核心章節自己對照原文讀。
- 表格對齊整欄一起決定（0.55.1）：以前逐格判斷，同一欄短的置中、長的靠左。

## 支援的廠牌格式（2026-12-07 實測 Microchip KSZ8863、TI LM317／TPS54331、ST STM32F103C8／LD1117、ADI ADXL345、NXP PCA9685、Infineon TLE4964-2K、Renesas RL78/I1D、Renesas（原 Intersil）ISL29125、onsemi NCP1117／LM358、Microchip（原 Atmel）ATtiny25/45/85／AT24C256C）

| | 章 | 圖說／表名 | 圖說位置 | 頁首頁尾 |
|---|---|---|---|---|
| Microchip | `3.0 TITLE` | `FIGURE 3-1:`／`TABLE 3-1:` | 圖上方（有外框） | `DS…-page N` |
| TI | `6 Specifications` | `Figure 7-1.`／`Table 6-1.` | 圖**下方**、常左右並排 | `Product Folder Links`、`SLVS… – 日期 www.ti.com` |
| ST | `5 Electrical characteristics` | `Figure 12.`／`Table 5.` | 圖上方 | `DS5319 Rev 20 11/115`、`DocID… Rev …`、章名＋型號 |
| ADI | **沒有編號**（`SPECIFICATIONS`） | `Figure 3.`／`Table 9.` | 圖**下方**、雙欄排版 | `Rev. 0 \| Page 2 of 24` |
| NXP | `1. General description` | `Fig 1.`／`Table 5.` | 圖**下方**（圖說下有分隔線） | `Rev. 4 — 日期 N of 52`、`legal disclaimers`、每頁頁首 |
| Infineon | `2 Functional description` | `Figure 2`↵標題（**沒有標點**、分兩行）／`Table 2` | 圖**下方**（有外框） | `Data Sheet 7 Revision 1.2, 日期`、每頁頁首印**章名** |
| Renesas（MCU） | `2. ELECTRICAL SPECIFICATIONS` | 時序圖、連接圖**大多沒有圖說**（上方一行粗體標題）；`Figure 1 - 1 …` | 圖上方 | `R01DS0244EJ0241 Rev. 2.41 Page 36 of 103`、頁首「型號 章號. 章名」 |
| Renesas（原 Intersil） | **沒有編號也沒有書籤** | `FIGURE 1.`（兩個圖說常在同一列）／`TABLE 1.` | 圖下方、局部雙欄 | `5 FN8424.2 日期 Submit Document Feedback` |
| onsemi | **沒有編號也沒有書籤**（全大寫 `MAXIMUM RATINGS`） | `Figure 3. …`（首頁常 3 張並排、靠得很近）／表名多半沒有 | 圖**下方**，圖與圖說之間常夾一段說明文字；局部雙欄 | `www.onsemi.com Share Feedback`、`3 Your Opinion Matters` |
| Microchip（原 Atmel） | `1. Pin Configurations`（書籤） | `Figure 4-1. …`／`Table 5-1.`（編號與標題分開） | 圖上方；暫存器圖畫成格子 | `ATtiny25/45/85 [DATASHEET] 21`（目錄頁羅馬數字）、`2586Q–AVR–08/2013` |

- 分章優先用 **PDF 書籤第一層**（七份都有，ADI 沒編號的章、TI 雙欄封面的第 1、3 章、LD1117 只在目錄的章都靠它抓到）；沒有書籤或對到不到 3 章才用文字偵測（章號依序遞增、最多跳一章的最長一串，排除 TI 頁尾頁碼、`1 ADJUST`、ST `8 MHz`）。
- 圖說位置＝全書最近距離投票（細長分隔線不算），打平時依廠牌（TI／ADI／NXP 在下）；雙欄頁（ADI）只取圖說那一欄，置中圖說＝跨欄整頁圖；圖說範圍以「Figure N」那一行為準（ADI 會把圖裡最後一列標籤和圖說放同一區塊）。
- `init` 自動寫進 `doctrans.json`：型號（首頁像料號的最大字，ADI 最大字是「g」）、副標（首頁上方 1/4、字級 ≥12.5 的非章標題行）、文件編號、版權（含 NXP「© 公司 年份」）、A4／Letter、章號是否帶 `.0`、頁首頁尾（含出現在六成以上頁面的短行）。不對就手改（`fig_caption` 可強制 above／below）。
- markitdown 常把頁首頁尾併成**表格的一列**（Infineon、Renesas、Intersil、TI、Microchip 都有）：`is_noise` 只看有字的格判斷，濾掉後留下的孤立 `| --- |` 分隔列一起拿掉。
- 沒有圖說的圖（`init` 偵測到圖說數 < 頁數/10 時 `fig_uncaptioned: true`，Renesas MCU）：`figures` 另外找向量繪圖群（扣掉表格、頁首頁尾），以正上方的粗體標題命名、編號 `P36-1`（頁-序）；翻譯前 `run` 會先 `scan`，把 `[[FIG P36-1]]` 併在原文標題行後面讓 Gemini 原樣保留，排版時放回原位（圖上只印標題、不印編號）。
- 小節／章標題要**粗體或比內文大**：Infineon 圖裡的尺寸「1.32 Pin 1」、Renesas 表格儲存格「2.0 Mbps」「3.0 V ~ 32 V」曾被當成小節。圖說號碼後面沒標點時要換行接標題：左右對齊的內文「Figure 8-1  shows」（KSZ）、ADI 換行後單獨一行的「Figure 5」都不是圖說。
- 並排的圖（同一列 2～3 個圖說，常在同一個文字區塊）：依相鄰圖說中心切欄，比一欄寬的繪圖／點陣圖／外框裁到欄寬；表格（find_tables 3 列 2 欄以上）、頁首頁尾（不分欄）都是邊界；局部雙欄頁另一欄的窄段落不當邊界。三張並排或局部雙欄的圖偶爾會帶到鄰圖邊緣或另一欄文字，`figures` 總覽要看。
- 沒有書籤時文字偵測到的章，要在 PDF 上是**粗體或大字**才算（`figures.confirm_chapters`）；沒有有編號的章（onsemi、ADI、Intersil）就整份依大小切段、圖不找小節（onsemi 封面「1.0 A Low-Dropout」曾被當成小節）。
- 圖範圍只得到細條（<30pt）時，跳過緊貼圖說的連續說明文字重試（onsemi「Resistor R2 sets…」）；緊貼圖說 25pt 內的格線「表格」就是圖本身（Atmel 圖 4-2）；同一列水平不重疊的圖說都算並排（onsemi 首頁三張靠得近）。
- 首頁型號同字級時取最先出現的；「NCP1117, NCP1117I,」型號清單取第一個，副標不收型號清單行；每頁都有但不到 12 字的短行（「out」「(Pb−Free)」「Reserved」）不當頁首。
- 限制：ADI、Intersil、onsemi 的章沒編號，圖靠譯文裡的 `[[FIG N]]` 標記放回（沒標記的圖找不到所屬小節）；Renesas 沒圖說的圖若標題在原文找不到（或沒有標題），只能依小節放到該節最後；其他廠牌（Maxim、Nordic、Silicon Labs…）沒實測過；三張並排或局部雙欄的圖偶爾帶到鄰圖邊緣或另一欄文字，`init` 後先看 regions 與 `figures` 總覽再跑全文。
