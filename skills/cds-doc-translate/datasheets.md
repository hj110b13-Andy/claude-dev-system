# cds-doc-translate：規格書各廠牌格式（翻規格書時才讀）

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
