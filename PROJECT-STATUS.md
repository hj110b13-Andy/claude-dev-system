# 專案狀態（v0.74.0）

這份寫「現在是什麼狀態、哪些做完、哪些有限制」。還開著的問題看 `docs/PROJECT-ISSUES.md`；架構看 `docs/ARCHITECTURE.md`；每版改了什麼看 `CHANGELOG.md`、`docs/whats-new.md`；進行中的工作看 `PROGRESS.md`；2026-11-12 健檢的逐條處理看 `PROJECT-AUDIT-REPORT.md`。

## 結論

可以正式使用。Windows 每天在用；雲端（Ubuntu 24.04）從 0.62 起實際安裝並執行 hook。沒有做到一半的功能；還沒實際確認的列在〈待驗證〉。

## 功能完整度

| 功能 | 狀態 | 自動化驗證 |
|---|---|---|
| 安裝、更新、解除安裝、驗證、狀態（`install.py`） | 完成 | 單元測試；安裝 → 更新 → 解除安裝的完整循環 |
| 全域規則與 13 個 skill | 完成 | 安裝雜湊與區塊；文件一致性測試 |
| hook（`hooks/usage_guard.py`，8 個事件）：用量提醒、查證與交報告守門、專案自動化、壓縮後重新開工、規則更新提醒 | 完成 | 各事件端到端的輸出形狀；電腦與雲端每天實際執行 |
| 兩道關卡（`gate.py`）：動手前逐句確認、回答送出前檢查 | 完成 | 判定與流程有測試，檢查模型用替身；模型實際判得準不準只有使用紀錄 |
| 電腦、雲端、Duet 互通（`bridge.py`、收訊外掛） | 完成；雲端帶入現況待驗證 | 遮金鑰、狀態、帶入訊息有測試；真的收送在電腦實測過 |
| 雲端自動安裝與開關（`installer/cloud/`） | 完成 | 腳本有測試；2026-12-22～23 在真的雲端對話跑過 |
| 聯網搜尋與讀網頁（`websearch.py`，用到才呼叫，不註冊 MCP） | 完成 | 切換順序、限流判斷、多把金鑰有測試；真的連線要手動跑 |
| 多把金鑰輪替、Gemini 模型輪替、模型品質排序（`keypool.py`、`gemini_pool.py`、`model_quality.py`） | 完成 | 單元測試 |
| 影片（`video.py`）：搜尋、逐字稿、截圖、數據、問答、下載 | 完成 | 線上回應的解析有測試（照官方格式寫的樣本）；真的連 YouTube 要手動跑 |
| 翻譯文件（`doctrans.py`）：規格書、論文、保留原版面 | 完成 | 只有部分邏輯有測試，成品靠逐段對照檔人工核對 |
| 圖片處理（`imgkit.py`）、看畫面與操作電腦（`screen.py`，只支援 Windows） | 完成 | 只有部分邏輯有測試 |
| 設定視窗、exe、自我更新 | 完成 | 邏輯層有測試；視窗有真的開起來操作的測試（預設在沒有螢幕、Windows、macOS 略過） |
| 維護工具：記憶體閘門、殘留程序、磁碟清理、專案盤點、依賴圖、文件比對、agent 稽核、規則統計 | 完成 | 單元測試 |
| 自我測試（`install.py selftest`，11 題） | 完成 | 判定邏輯有測試；題目要手動跑（花對話額度） |
| 發布：`config/VERSION` 一改就自動打 tag、建 exe、附到 Release | 完成 | 每次發布實際執行 |

## 驗證過的環境

| 環境 | 驗證到什麼程度 |
|---|---|
| Windows 11、Python 3.14 | 實機安裝並每天使用 |
| Windows（GitHub Actions）、Python 3.10／3.12／3.14 | 每次 push 跑全套測試；exe 打包後有不開視窗的冒煙測試 |
| 雲端 Ubuntu 24.04、Python 3.13 | 真的雲端對話裡安裝、更新、開關、執行 hook 都跑過（2026-12-22～23） |
| macOS | 只有單元測試通過（2026-11-12，GitHub Actions）；登入憑證在鑰匙圈，用量提醒讀不到用量 |
| 一般 Linux 桌機 | 沒有實機裝過 |

## 待驗證

- 新開的雲端對話掛好 secrets 後，同一輪有沒有帶入【其他 Claude 現況（hook）】（0.75.2 修正；12/27 實測 0.75.1：沒掛 secrets，第一則訊息沒帶入）。
- 影片 5--BfvwPlBA 用 yt-dlp 路線重抓，12:10 的「the fourth element」兩次都在（0.75.2 修正，雲端連不到 YouTube）。
- 設定視窗測試在 Windows 上跑一次：設 `CDS_WINDOW_TEST=1` 後執行 `python -m unittest tests.test_gui_window`（目前只在 Linux 虛擬螢幕跑過）。
- 自動字幕去重複用真的 YouTube 影片對一次（這次的環境連不到 YouTube）。
- 電腦開機時網路還沒通，收訊外掛 1.4.0 會不會自己接上（0.74.0 修；目前只用本機假中繼測過。12/24 重開機時舊版沒接上）。
- 開著 VS Code 對話時更新，啟動小程式能不能換成新版（0.74.0 修）。
- 電腦上的 token 用量有沒有降（省下的數字是雲端照劇本模擬）。

## 已知限制

- 外部服務改版（YouTube、yt-dlp、Gemini、各搜尋來源、Anthropic 用量端點）測試抓不到，要實際呼叫才知道。
- YouTube 擋雲端 IP：雲端只有搜尋可用；逐字稿改由 Gemini 讀影片（要金鑰），截圖與下載不行。
- 雲端推不了 tag，也不執行狀態列；用量改由 `claude -p` 或自己的主機讀。
- 已經在跑、邊產生邊顯示的對話扣不住回答，沒通過檢查時只能補「更正：」；靠送出前先檢查草稿避免。
- Jina 免金鑰每分鐘 20 次、只能讀網頁；有些網站會拒絕它。
- exe 沒有程式碼簽章（第一次開會被 SmartScreen 擋）；`.sha256` 只能防下載損毀。
- hook 寫狀態檔最多等 0.3 秒的鎖，拿不到就不帶鎖寫：極端並發下可能多提醒一次，不會損毀檔案。
- 大檔不拆（hook 與工具要能單檔執行）：`usage_guard.py`、`gui.py`、`gui_model.py`、`video.py`、`gate.py`、`imgkit.py`。
- 「全域設定＋專案覆蓋」的讀法有三份（`procs.py`、`resgate.py`、hook）；`cleanup.py` 無法知道別場對話是不是還開著，只看 24 小時內有沒有動過。

## 維護時要知道的

- 改完跑 `python -m unittest discover -s tests`；Linux 要連視窗一起測：`xvfb-run -a python3 -m unittest discover -s tests`（要有 tkinter）。
- 發布：改 `config/VERSION`、`CHANGELOG.md`、`docs/whats-new.md` 後推 main，tag 與 exe 自動產生；已發布的版本號之後再改到發布內容，測試會擋。
- 加新的 hook 標籤：同時加進 `rules/workflow.md`〈hook 標籤對照〉。改 `rules/core.md`：`core-detail.md` 同步；巡檢的固定 prompt 三處要逐字相同。README 與 docs 的數字、清單由 `tests/test_docs_consistency.py` 比對。以上都有測試會擋。
- 改 `tools/bridge-plugin/` 要一起提高外掛版本號，否則使用中的電腦不會更新。
- 改到被多處引用的介面前，先看 `docs/ARCHITECTURE.md` 第四節的跨檔引用。

## 數字（2026-12-24，Linux，Python 3.12，有虛擬螢幕）

測試 901 項；覆蓋率 72%（`gui.py` 0% → 77%、`video.py` 42% → 68%；最低的是 `doctrans.py`、`imgkit.py`、`screen.py`，17～26%）；受版控的 Python 檔 89 個。
