# claude-dev-system

把 Stock-web 專案系統優化中「成熟且驗證過」的通用流程，封裝成可跨專案、跨裝置安裝的 Claude Code 全域工具。
版本見 `config/VERSION`（這裡不寫死數字；0.27.0 健檢時這行還寫著「目前 0.9.5」），相容範圍見 `config/compat.json`，變更見 `CHANGELOG.md`。
整體架構與資料流見 `docs/ARCHITECTURE.md`；目前的功能完整度與已知限制見 `PROJECT-STATUS.md`；2026-11-12 全方位健檢的問題清單與處理結果見 `PROJECT-AUDIT-REPORT.md`。

## 內容與分層

| 目錄 | 內容 | 安裝到（`<CLAUDE_HOME>`＝`~/.claude`） |
|---|---|---|
| `rules/` | 通用規則（分層說明見 `rules/README.md`）；`core.md` 是唯一會進 CLAUDE.md 的部分 | `claude-dev-system/rules/`；`core.md` 另合併進 `CLAUDE.md` 標記區塊 |
| `skills/` | `cds-agent-dispatch`、`cds-safe-refactor`、`cds-doc-governance`、`cds-feedback-audit`、`cds-blast-radius`、`cds-verify-app`、`cds-session-pickup`、`cds-project-init`、`cds-project-audit`、`cds-modularize`、`cds-websearch`（0.29.0：用到才呼叫的搜尋／抓頁）、`cds-doc-translate`（0.43.0：英文規格書 PDF → 繁中語意整理版，仿原書版面；0.44.0 起支援 Microchip、TI、ST 格式，0.45.0 加 ADI、NXP，0.46.0 加 Infineon、Renesas（含沒有圖說的圖），0.47.0 加 onsemi、舊 Atmel）、`cds-image`（0.53.0：看懂圖、處理圖的通用做法——網格讀座標、驗證圖、加框廣角＋特寫、拼圖、壓縮、Office 檔內嵌圖片檢查）（皆有 frontmatter） | `skills/<名稱>/`（Claude Code 原生個人 skill 位置） |
| `hooks/usage_guard.py` | 用量守門 hook、查證守門 hook（Stop：問答題回覆含年份／數字卻沒「來源」段 → 0.34.0 起只記下，下一則提醒，不在原回答下面補段）、壓縮後重新開工 hook（SessionStart：對話被壓縮後重新注入開工清單與專案健康檢查，壓縮滿 3 次建議開新對話）、派工補充 hook（SubagentStart：agent 開工時補語言、工作目錄與分支、記憶路徑、核對清單）、交報告守門 hook（PreToolUse SubagentHandback＋SubagentStop 後備：agent 報告不合格退回一次）（通用版；門檻讀設定檔） | `claude-dev-system/hooks/`，並在 `settings.json` 註冊 8 個事件：UserPromptSubmit、PostToolUse、Stop、SessionStart、SubagentStart、PreToolUse（攔 `SubagentHandback`、`WebSearch`，0.59.0 起加上改檔與 Bash／PowerShell 的動手前確認）、SubagentStop、MessageDisplay（0.59.0：回答檢查過才顯示）（唯一來源：`installer/cds/settings_ops.py` 的 `HOOK_SPECS`） |
| `tools/` | `gate.py`（0.59.0 兩道關卡：動手前逐句確認、回答檢查過才顯示；`gate.py off` 可關）、`depgraph.py`（依賴圖／循環閘門）、`moduleInventory.py`（模組盤點）、`progress-diff.py`（文件瘦身逐句比對）、`project-scan.py`（專案盤點）、`cleanup.py`（安全清理：worktree、對話暫存、npm cache、.next；預設只列清單）、`procs.py`（列出這場對話跑太久的工具指令程序，只列不殺）、`resgate.py`（重型工作記憶體閘門與延後清單）、`agent-audit.py`（量派出的 agent 有沒有照規則做：讀記憶、先讀 web-quick、被守門退回幾次等；只讀對話紀錄，`--detail` 逐個 agent 列事件、`--json` 給程式用）、`websearch.py`（0.29.0：直接當 MCP 客戶端呼叫本系統註冊的搜尋／文件服務，免費優先、限流自動換金鑰版、大結果存檔；伺服器清單由安裝器寫在 `config/websearch-servers.json`，含金鑰、只在本機）、`rule-stats.py`（0.28.0：每個 hook 提醒／守門觸發幾次、退回幾次、最後一次，列出沒觸發過的；只列清單不改規則）、`video.py`（影片：搜尋、逐字稿、截圖、數據、Gemini 問答；選用，需 `--with-video`）、`screen.py`（0.42.0：看使用者電腦畫面並操作——截桌面或視窗、點擊、打字（走剪貼簿貼上，不受注音輸入法影響）、按鍵、開程式；Windows 全功能、macOS 只截圖；系統管理員視窗只截不點）、`doctrans.py`＋`doctrans_lib/`（0.43.0：規格書繁中語意整理流水線——init 自動分章、Gemini 免費方案分段翻譯、圖中文字中文化、語意審閱、數字比對、仿原書版面 PDF；選用相依 markitdown／pymupdf／markdown）、`imgkit.py`（0.53.0：看圖與處理圖——info／sheet／grid／crop／annotate／compress，Office 檔內嵌圖片檢查 images（xlsx／docx／pptx）、用 Office 匯出實際畫面 render（Windows）；相依 Pillow、openpyxl、pywin32，含在開發工具裡）；不寫死路徑，全用參數 | `claude-dev-system/tools/` |
| `config/` | `VERSION`、`compat.json`、`dispatch-config.json`（用量門檻、方案期間、模型表；專案 `.claude/dispatch-config.json` 優先於全域）、`web-sources.json`（聯網來源：免金鑰搜尋 MCP 與 WebSearch 上限 env，選用）、`video.json`（影片來源：要 pip 的套件與 video.py 預設值，選用） | `claude-dev-system/config/`（dispatch-config 可自行修改，更新時保留；本機金鑰與開關在 `local.json`，不進 repo） |
| `installer/` | `install.py`＋`cds/` 模組（只用 Python 標準庫） | — |
| `tests/` | 安裝器與工具的自我測試 | — |
| `docs/` | 安裝、更新、解除安裝、跨裝置、故障排除、相容版本 | — |

**全域只放通用能力**；業務規則、資料模型、專案命令留在各專案 CLAUDE.md（規格 10.1）。專案規則與全域規則衝突時以專案為準。
本工具**不宣稱**靠 CLAUDE.md 就能控制所有行為：CLAUDE.md 區塊只是載入給模型的指引；真正自動執行的只有 hook（`hooks/usage_guard.py` 一支腳本，上表列的各項守門與提醒都在裡面；檔名沿用最早只有用量守門時的名字）。

## agent 開工補充與交報告守門：版本需求與已知限制

0.21.0／0.22.0 加了兩個 hook（`hooks/usage_guard.py`）：`SubagentStart`（agent 開工時用 `additionalContext` 補語言、工作目錄與分支、記憶路徑、自我核對清單）與 `PreToolUse`（matcher `SubagentHandback`，agent 交報告時核對，不合格用 `permissionDecision: "deny"` 退回一次）。核對日期 2026-11-11；下列版本號都對得回官方 changelog（https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md）與官方文件（https://code.claude.com/docs/en/hooks.md、https://code.claude.com/docs/en/tools-reference.md）原文。

| 功能 | 最低 Claude Code 版本 | 依據 |
|---|---|---|
| `SubagentStart` hook 事件 | 2.0.43 | changelog 2.0.43：「Added the `SubagentStart` hook event」 |
| `SubagentStart` 的 `additionalContext` 注入 | **查不到起始版本**（changelog 沒有單獨一條） | 官方文件 hooks.md〈SubagentStart〉現行寫明可回傳；GitHub issue #23885（2026-02-07）已把它當既有能力；issue #52628 在 2.1.119 實測可用。2.1.265 修過「resume 的 subagent 把 SubagentStart context 移出 prompt 前綴、破壞 cache」 |
| PreToolUse／PostToolUse 等 hook 在 subagent 內觸發時帶 `agent_id`、`agent_type` | 2.1.69 | changelog 2.1.69：「Added `agent_id` (for subagents) and `agent_type` (for subagents and `--agent`) to hook events」 |
| 聯網 MCP 工具延後載入（註冊時加 `"alwaysLoad": false`） | 2.1.287 | 官方 mcp 文件〈Defer a server's tools〉：「Requires Claude Code v2.1.287 or later」；低於此版安裝器照舊註冊，不會壞，只是 firecrawl 的工具定義每次請求都帶著 |
| `SubagentHandback` 工具（agent 交報告經這個工具，PreToolUse 才攔得到） | **2.1.271** | tools-reference.md：「Requires Claude Code v2.1.271 or later」；changelog 2.1.271：auto mode 下 subagent 改用專屬 hand-back 呼叫交報告 |

**`SubagentHandback` 只在這些情況存在**（tools-reference.md）：**auto mode**、subagent 由 Agent 工具在本機執行且**不是 fork**（`subagent_type: "fork"`）。不是 auto mode、或是 fork，agent 就用一般文字交報告，PreToolUse 守門不會觸發。官方文件沒有說明有 structured output schema 的 agent 會不會用這個工具，這點**查不到**，不要假設。

**低於最低版本會怎樣**
- 低於 2.0.43：沒有 `SubagentStart` 事件，開工補充不會執行；不會壞，只是 agent 沒被補充。
- 2.0.43 以上但低於 2.1.271：開工補充照常；交報告守門永遠不會觸發（沒有 `SubagentHandback` 工具），**會漏擋、不會壞**。
- 2.1.271 以上但不是 auto mode：同上，守門不觸發。
- 守門靠 payload 的 `agent_id`（2.1.69 起才有）；低於 2.1.69 的版本沒有 `SubagentHandback`，到不了這一步（我的推論，非官方原文）。
- 2.1.296 是這台實測兩個 hook 都有觸發的版本（`config/compat.json` 的 `tested`）。

**已知限制**
- 守門退回上限：官方文件 hooks.md 寫「up to three times」，之後 agent 會不經這個工具結束、主對話收到一則說明；我們自己只擋同一個 agent 一次。
- `SubagentStart` 的 `additionalContext` 受 hook 輸出約 50 KB 上限影響（issue #52628 在 2.1.119 實測，超過會存檔只留預覽）；我們注入的內容遠小於此。
- 相關 GitHub issue 現況（2026-11-11 查）：#86569（SubagentStop 的 block 在有 structured output schema 時被丟棄）已 closed／not planned，我們不用 SubagentStop 擋，**不影響**；#85917（SubagentStop 的 additionalContext 到不了 agent）已 closed／not planned，我們用的是 SubagentStart，**不影響**；#87065（SubagentStop matcher 在 `agent_type` 為空時被繞過）仍 open，我們不用 SubagentStop，**不影響**（changelog 2.1.275 另已修）；#91910（subagent 自己 auto-compact 時，PreCompact／PostCompact／SessionStart(compact) 不帶 agent 欄位，2.1.322 仍在）仍 open，**不影響這兩個 hook，但會影響既有的「壓縮後重新開工」hook**（它可能對 subagent 的壓縮也注入主對話清單）。

## 必要條件

- Python ≥ 3.10（安裝器、hook、工具都只用標準庫；選用的影片來源例外，`--with-video` 會 pip 裝 yt-dlp 等）
- git（從版本庫取得本工具）
- Claude Code ≥ 2.1.0、< 3.0.0（實測 2.1.296）
- Node.js：本工具不需要（影片來源抓 YouTube 建議裝 Deno，見下方第 6 步）

## 安裝

```bash
git clone https://github.com/hj110b13-Andy/claude-dev-system.git ~/Documents/Claude/claude-dev-system   # 位置可自選
cd ~/Documents/Claude/claude-dev-system
python installer/install.py check      # Windows 用 py -3 代替 python
python installer/install.py install
python installer/install.py verify     # 全部 ✅ 才算完成；正在跑的對話也會即時套用
```

安裝會做：①備份 `settings.json` 與 `CLAUDE.md` 到 `~/.claude/backups/claude-dev-system-<時間>*`；②複製規則／工具／hook／設定到 `~/.claude/claude-dev-system/`、skills 到 `~/.claude/skills/cds-*`；③在 `settings.json` 只**新增**指令結尾帶 `# claude-dev-system` 的 hook（若已有你自己的 `usage_guard.py` hook 就不重複註冊、不寫檔）；④在 `CLAUDE.md` 末端加 `<!-- claude-dev-system:begin … -->`～`<!-- claude-dev-system:end -->` 區塊，區塊外一字不動；⑤（0.38.0）在 `settings.json` 的 `skillOverrides` 補上 `config/skill-overrides.json` 列的 12 個 claude.ai 同步 skill 為 `name-only`（只列名稱、不帶說明，功能都在、點名就能用；實測每場對話固定成本少約 2,700 token；`chrome-browser` 不在清單）——只補還沒有的項目、你自己設過的值不覆蓋，解除安裝只移除本工具加的且沒改過的；這台不要就在 `~/.claude/claude-dev-system/config/local.json` 加 `"skillOverrides": false` 再 `update`；⑥安裝紀錄（版本、每個檔的雜湊、加了哪些條目）寫在 `~/.claude/claude-dev-system/manifest.json`。
不碰 `permissions`、`model`、`language`、`statusLine`、`enabledPlugins`、其他 hooks、`skillOverrides` 裡你自己的項目與 `~/.claude/commands/`。不會把任何金鑰或 `.credentials.json` 打包進工具。
細節：`docs/install.md`。
回覆語言（0.28.0）：`python installer/install.py web --language 繁體中文` 寫入 `settings.json` 的 `language`；`--language off` 移除。專案要「改完程式自動跑測試」就在專案 `.claude/dispatch-config.json` 加 `"verifyGate": {"command": "<測試指令>", "timeoutSec": 120}`。

## 設定視窗（不用打指令）

```bash
python installer/install.py gui        # Windows：py -3 installer/install.py gui
```
所有選用項目、金鑰（框內顯示目前值、可測試、可填「哪個帳號申請的」備註）、用量守門開關與門檻、目前用量（5 小時／7 天 %）、背景任務巡檢（每 N 分鐘）、WebSearch 上限、下載資料夾、Claude in Chrome 都在視窗裡改；底下會列「將變更 N 項」，按「套用」才動，按「取消」回到實際狀態。開啟與套用後都重讀真實檔案，畫面不會和實際不一樣。缺 ffmpeg／PowerShell 7／faster-whisper 有安裝按鈕。頂端「功能總覽」按鈕列出歷來新增了什麼（「版本／類型／內容」表，內容來自 `docs/whats-new.md`，0.51.0）。打包成 exe 與視窗內更新見下方「執行檔」一節（原寫「在下一版」，早已做好）。
**「用量守門」開關是整支 hook 的總開關**：關掉後 8 個事件全部不註冊，查證守門、專案自動化、壓縮後重新開工、agent 開工補充與交報告守門、工具後提醒會一起停（規則文字仍在）；只是不想被用量提醒打斷，改調門檻就好，不要關這個開關。

## 專案自動化（0.11.0；裝好後不用對任何專案做事）

每場對話開工時 Claude 自己判斷：資料夾沒有 CLAUDE.md 且算得上專案（git 或原始碼 ≥10 檔）→ `cds-project-init` 立規矩（專案 CLAUDE.md、盤點、依賴閘門、PROGRESS.md），做完一句話告知；舊專案沒有盤點索引 → `cds-project-audit` 產出 `docs/PROJECT-INVENTORY.md`、`docs/ARCHITECTURE.md`、`docs/PROJECT-ISSUES.md`，問題達門檻只問一次「要不要分階段重整」（答過不再問）；說要就 `cds-modularize` 照 A～E 五階段做，刪任何東西前七項確認。小腳本資料夾什麼都不做。開關與門檻在設定視窗「核心」區（`projectAutomation`）。盤點工具 `tools/project-scan.py`（Python 與 JS／TS 的依賴圖、循環、大檔、入口、索引比對）。

## 執行檔（不用裝 Python 也能開設定視窗；Windows）

從 [Releases](https://github.com/hj110b13-Andy/claude-dev-system/releases/latest) 下載 `claude-dev-system-settings.exe`，直接開。第一次 Windows SmartScreen 會擋（沒有程式碼簽章）：按「其他資訊」→「仍要執行」。
- exe 內含一份規則／工具／skill 快照；頂端「檢查更新」比對 GitHub 的版本，按「是」就一次做完：下載規則／工具到 `~/.claude/claude-dev-system/app/` → 套用到 Claude Code → 視窗程式（exe 本身）有新版就自動下載（核對 Release 附的 sha256）、換掉並重開視窗。exe 只需要手動下載這一次。
- hook 與影片工具仍需要系統有 Python ≥3.10（exe 內建的 Python 不能代替）；環境區會顯示找到的是哪個 Python，沒有就有「開下載頁」按鈕。
- 自己打包：`py -3 -m pip install pyinstaller && py -3 installer/build_exe.py`，產物在 `dist/`。推 `v主.次.修` 標籤（例如 `v0.27.0`；必須等於 `v`＋`config/VERSION`，不一致會被擋下不發布）時 GitHub Actions 會自動打包並附在 Release。

## 自我測試（確認 Claude Code 真的會自己用這些工具）

```bash
python installer/install.py selftest --list          # 列題目（題數以 config/selftest.json 為準；原寫九題，0.27.0 健檢時實際 11 題）
python installer/install.py selftest                 # 全跑（原估約 20～40 分鐘、每題一場短對話的用量；Chrome 題要瀏覽器開著）
python installer/install.py selftest --smoke         # 快測：只跑 selftest.json 的 smoke 三題（約 10 分鐘）；--dry-run 只印指令不跑
python installer/install.py selftest --only video --only live-data
```
每題在全新無頭 `claude -p` 對話裡只給問題、不提工具名，讀它實際呼叫的工具與 `config/selftest.json` 的預期比對（例如停車場題要先打 TDX 再跨索引、即時數值題不得用 firecrawl 抓頁、影片動作題要走 Gemini `ask`）。改了規則就跑一次；視窗核心區也有同一顆按鈕。

## 選用：聯網來源

```bash
python installer/install.py update --with-web            # 放寬內建 WebSearch 上限＋UTF-8 env＋免金鑰來源（搜尋 parallel、exa；文件 context7、deepwiki、mslearn；程式碼 grepapp）
python installer/install.py web --key cwa=… --key moenv=… --key openaq=… --key tdx_id=… --key tdx_secret=… --key tavily=… --enable tavily
python installer/install.py web --key exa=… --key context7=… --key parallel=… --key firecrawl=…   # 搜尋類金鑰預設「免費優先」：免金鑰版與 <名稱>-key 版並存，規則撞限流才用 -key；--key-mode exa=always 改為一律用金鑰
python installer/install.py web --disable firecrawl      # firecrawl（JS 頁面抓取）0.7.0 起預設開、只當讀整頁第三步；不想要就關（原寫「預設關」，與 config/web-sources.json 不符）
```
聯網來源整體預設不啟用（要 `--with-web` 或 `install.py web` 才開）。**0.30.0 起啟用後預設不註冊 MCP**，改由 `tools/websearch.py`（skill `cds-websearch`）用到才呼叫同一批服務，每個請求省數千 token；`install.py web --web-transport mcp` 可改回註冊 MCP。用官方 `claude mcp add --scope user` 註冊，不覆蓋你自己同名的 MCP 或 env；`web --off` 或 `uninstall` 只移除本工具登記過的。規則 `rules/web-sources.md` 列出實測過的免金鑰開放 API（天氣、空氣品質、地震、潮汐、匯率、加密貨幣、台股／美股、全球新聞、論文、假日、百科、地理編碼、航班位置、停車場）、社群論壇與程式難題的查法、查證型回答格式、教操作前先核對畫面。細節：`docs/web-sources.md`。

## 選用：影片來源

```bash
python installer/install.py update --with-video          # pip 裝 yt-dlp、youtube-transcript-api；tools/video.py 可用
python installer/install.py web --key youtube=… --key gemini=…   # 選用：YouTube Data API（數據、留言）、Gemini（真的看畫面）；聯網來源沒啟用時這行只存金鑰，不會順便註冊 MCP（0.27.0 起）
python ~/.claude/claude-dev-system/tools/video.py setup  # 檢查 ffmpeg、faster-whisper、金鑰（Windows 用 py -3）
```
讓 Claude 找影片、拿逐字稿（字幕優先，沒字幕用本機 faster-whisper）、切關鍵畫面或指定時間點截圖、錄一段進行中的直播、查觀看數與留言、用 Gemini 逐幀看影片、使用者要存檔時最高畫質下載；YouTube 以外的網站與本機 mp4 同一套。全部免費，不裝第三方 YouTube MCP。細節與金鑰註冊步驟：`docs/video.md`。

## 選用：開發工具（0.41.0）

```bash
python installer/install.py update --with-devtools       # pip 裝 markitdown、pymupdf、markdown、pillow、openpyxl、pywin32（只 Windows）；有 npm 時補 pyright、typescript-language-server，並裝官方 LSP 外掛
python installer/install.py devtools --show              # 只檢查
```
- **markitdown**（微軟）：把 PDF、Word、Excel、PPT 轉成 Markdown 再讀，規則會叫 Claude 先轉再分段讀。
- **LSP 外掛**（`pyright-lsp`、`typescript-lsp`，Anthropic 官方市集）：Claude 改 Python／TS 檔後立刻看到型別錯誤與漏 import，並能依符號找定義、引用；`claude plugin details` 量到固定 token 約 0。只用 VS Code 擴充功能的機器沒有官方市集，安裝器會先 `claude plugin marketplace add anthropics/claude-plugins-official`。外掛在新對話生效。
- **Pillow、openpyxl、pywin32**（0.53.0）：給 `tools/imgkit.py`／skill `cds-image` 看圖定位、畫框標註、壓縮、檢查 Excel／Word／PowerPoint 裡的圖；pywin32 只在 Windows 裝（用來呼叫 Office 匯出實際畫面）。
- 設定在 `config/devtools.json`（要加別的語言就加一項 `lsp`）。`--off` 只取消登記，不解除安裝。
- 查到但還沒接的工具（要註冊金鑰的搜尋備援、實測沒省 token 的工具）記在 `docs/tool-candidates.md`。

## 新裝置安裝流程（給在新裝置上執行安裝的 Claude Code 看）

照順序做；**每個「問」都要停下來問使用者，不可自行決定**。

1. `check` → 缺 Python ≥3.10、git、`claude` 指令任一就先請使用者裝好。
2. 先問使用者要用**設定視窗**還是逐項指令：視窗 → `python installer/install.py gui`（或直接從 Releases 下載 exe，見「執行檔」節），裡面有同樣的選項與金鑰輸入框，使用者自己勾完按套用即可，下面第 3～10 步只需在視窗裡確認；指令 → 繼續往下。
3. **問：要不要啟用聯網來源？**（建議要；不啟用則只有規則沒有工具）→ 要就 `install --with-web`，否則 `install`。
4. **問：有哪些金鑰要填？** 逐一列出，使用者有的才填，沒有的跳過、功能自動退回免金鑰來源：
   | 金鑰名 | 用途 | 沒填的影響 |
   |---|---|---|
   | `cwa` | 中央氣象署：台灣鄉鎮預報、潮汐、地震報告、警特報 | 天氣退回 Open-Meteo（全球模式），潮汐只能用農曆推算 |
   | `moenv` | 環境部：台灣各測站官方空品 | 退回 Open-Meteo 模式值 |
   | `openaq` | OpenAQ：國外官方測站空品 | 同上 |
   | `tdx_id`＋`tdx_secret` | 交通部 TDX：停車場平面／立體、車位、費率 | 停車場只能靠網頁 |
   | `tavily` | 搜尋＋擷取＋整站爬（填了要加 `--enable tavily`） | 少一個搜尋索引；可改免金鑰模式 `--enable tavily` 不填金鑰 |
   | `exa`、`context7`、`parallel`、`firecrawl` | 搜尋／文件／抓頁的「加大額度」金鑰，全部免費（exa 每月 $10、context7 1,000 次、parallel 註冊送 $20 一次性、firecrawl 1,000 credits／月）；預設免費優先，撞限流才用 | 完全不影響功能，只是免金鑰的限流較緊 |
   | `youtube` | YouTube Data API：觀看／按讚／留言數、熱門留言、日期篩選搜尋（影片來源用） | 影片仍能搜、拿逐字稿、截圖；只少數據與留言 |
   | `gemini` | Gemini：真的逐幀看影片、招牌文字、無聲影片（影片來源用） | 只能靠逐字稿＋截圖理解影片 |
   金鑰由使用者**自己在終端機**輸入 `web --key 名稱=值`，不要請使用者貼在對話裡。Google 兩把的註冊步驟（含第一次進 Google Cloud 會遇到的兩步驟驗證與條款畫面）在 `docs/video.md`；**要教使用者點哪裡之前，先用 Claude in Chrome 開到那個畫面核對**（規則 `rules/web-sources.md` 第 10 節），不可憑記憶寫步驟。
5. **問：要不要關 firecrawl？**（0.7.0 起預設開，只當讀整頁第三步；不想要就 `web --disable firecrawl`）。
6. **問：要不要啟用影片來源？**（讓 Claude 看 YouTube／網路影片／本機 mp4 的逐字稿與畫面）→ 要就 `update --with-video`（pip 裝 yt-dlp 等）；需要 ffmpeg（Windows `winget install Gyan.FFmpeg`）；再問 **要不要裝 faster-whisper**（沒字幕的影片才需要；`python -m pip install faster-whisper`，NVIDIA 顯卡另加 `nvidia-cublas-cu12 nvidia-cudnn-cu12`；體積約 1.5GB）。`youtube`／`gemini` 金鑰回到第 3 步的表。抓 YouTube 建議再裝 Deno（`winget install --id DenoLand.Deno`；yt-dlp 官方推薦、預設啟用）。
6b. **問：要不要啟用開發工具？**（markitdown 讀 PDF／Office 檔、Pillow 等看圖／處理圖套件（imgkit）、Python／TypeScript 的 LSP 外掛；建議要）→ 要就 `update --with-devtools`；LSP 需要 Node.js（`winget install OpenJS.NodeJS.LTS`），沒有時只裝 markitdown 並以 ⚠️ 提示。
7. `verify` 全 ✅ 才算完成；正在跑的對話會即時套用（hook、規則提醒、skill、設定都會重新讀），不用重開。安裝已自動把 12 個 claude.ai 同步 skill 設成 `name-only`（README「安裝」⑤；使用者 2026-11-29：「其他電腦也要照這樣設定，幫我寫進安裝流程」），不用問；使用者說那台不要才在 local.json 設 `"skillOverrides": false` 後 `update`。
8. **問：要不要啟用 Claude in Chrome？**（開網頁看狀況、操作需登入的網站、FB 社團、測自己的網站都靠它）→ 要就請使用者裝 Chrome 擴充「Claude in Chrome」、同帳號登入、在設定視窗勾「Enabled by default」按套用（或在對話打 `/chrome` 開）。Claude Code 第一次啟用 Chrome 時會自動登記 native host，登記後要重開 Chrome 一次。擴充功能本身安裝器裝不了。
9. **問：要不要裝 PowerShell 7？**（Windows 建議要；5.1 的 JSON 中文亂碼、`Get-Content` 編碼、不支援 `&&`／三元運算子等坑在 7 全部消失，Claude Code 會自動改用它）→ `winget install --id Microsoft.PowerShell --source winget --installer-type wix`（**要 MSI 版**，Store 版 Claude Code 偵測不到；會跳 UAC）。PowerShell 自身走 Microsoft Update 更新是安裝預設；若使用者想讓 Windows Update 一併接收其他 Microsoft 產品更新，請他自己到「設定 → Windows Update → 進階選項」打開，Claude 不代改。裝完重開 Claude Code。
10. **告知（不代做）：Windows 系統碼頁**。安裝器已用 env 修好 Python 子程序的中文輸出；若使用者還常遇到 PowerShell 5.1 讀無 BOM 檔亂碼，可自行開啟 Windows「Beta: 使用 Unicode UTF-8 提供全球語言支援」並重開機；副作用與取捨見 `rules/web-sources.md`「Windows 亂碼的三個根源與修法」。Claude 不可代改系統設定。
11. **問：用量門檻要設多少？** `config/dispatch-config.json` 的 `usageThresholdPct` 預設 5 小時 85%、7 天 97%；沒到門檻完全不提示也不動作，到了才注入收尾提醒。Max 方案的人常改 95／99。直接改兩個數字即可（0.7.0 起沒有方案概念），安裝器之後 update 會保留他的版本。
12. 已裝過舊版的機器：`git pull` → `update --with-web --with-video --with-devtools`（依他原本啟用的）→ 補金鑰 → `verify`。

## 更新

```bash
git pull
python installer/install.py status     # 看已安裝版本與 repo 版本
python installer/install.py update
python installer/install.py verify
```

更新前會再備份一次（只留安裝前那一份＋最近 9 份）。你改過的本工具檔案或 CLAUDE.md 區塊會**保留**，新版放在旁邊的 `.new` 檔讓你自己合併；確定要覆蓋加 `--force`。`dispatch-config.json` 例外：本來就是給你改的設定檔，不生 `.new`，新版新增的鍵會補上、你的值不動。降版需 `--force`。細節：`docs/update.md`。

## 解除安裝

```bash
python installer/install.py uninstall                 # 只移除帶標記的條目、區塊與本工具的檔案
python installer/install.py uninstall --restore-backup  # 另外用第一次安裝前的備份還原 settings.json
```

會印出移除了什麼；你改過的本工具檔案會保留（`--force` 才刪）。若移除後的 settings.json 與安裝前備份逐鍵相等，直接還原原檔（連排版都一樣）。`--restore-backup` 只認「安裝那一次」留下的備份：安裝前沒有 settings.json、或那份備份已不在（0.27.0 前只留最近 10 份，更新超過 10 次的舊安裝就沒有了）時不還原、會說明原因。MCP 移除失敗時結束碼是 1、安裝紀錄會留著，修好後重跑即可接著移除。細節：`docs/uninstall.md`。

## 跨裝置

本機安裝**不會**自動同步到其他電腦。做法：把本 repo 推到你自己的 Git 遠端（私人庫即可）→ 新裝置 clone → `install` → `verify`。個人偏好（permissions、model 等）與機密（登入憑證、API 金鑰）不在本工具內，各裝置自行設定。細節：`docs/cross-device.md`。

## 故障排除

常見問題（hook 沒觸發、verify ❌、區塊標記壞掉、Python 版本不符、Windows 中文亂碼）見 `docs/troubleshooting.md`。相容版本與未驗證平台見 `docs/compatibility.md`。

## 開發

```bash
python -m unittest discover -s tests -v
```

推到 `main`（或 `ci/<名稱>` 分支、開 PR）時 GitHub Actions 的 `tests` 流程會在 Windows 上用 Python 3.10、3.12、3.14 各跑一次同一套測試；推到 `ci/all-os/<名稱>` 另外加跑 ubuntu 與 macos（這兩個平台標「未驗證」，結果只供參考）。

修改後：更新 `config/VERSION`（語意化版本）、`CHANGELOG.md`；改到 manifest 結構時把 `installer/cds/__init__.py` 的 `MANIFEST_SCHEMA` +1 並在 `installer/cds/manifest.py` 的 `MIGRATIONS` 加遷移函式。通用規則更新後必跑自我測試（規格 11.5）；不可把單一專案的特殊需求升格成全域規則。
