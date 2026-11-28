# 跨裝置

| 類別 | 放哪裡 | 會不會跨裝置 |
|---|---|---|
| 工具原始碼（規則、skills、hook、安裝器） | 本 repo（推到你自己的 Git 遠端） | 會：各裝置 clone／pull 同一版本 |
| 本機安裝結果 | 各裝置的 `~/.claude/claude-dev-system/`、`skills/cds-*`、settings.json hook、CLAUDE.md 區塊 | **不會自動同步**：每台都要跑 `install` |
| 個人偏好 | 各裝置 `settings.json` 的 permissions、model、language 等 | 不在本工具內，各自設定 |
| 機密 | `.credentials.json`、API 金鑰、`.env.local` | 絕不進本 repo；由各裝置登入或自行放置 |
| 聯網來源 | 定義 `config/web-sources.json`、規則 `rules/web-sources.md` 在 repo；**是否啟用、金鑰、開關偏好**在各裝置 `~/.claude/claude-dev-system/config/local.json` 與 `~/.claude.json` | 定義會同步；啟用與金鑰每台各自 `install --with-web`／`web --key …` |
| 影片來源 | `tools/video.py`、`config/video.json` 在 repo；pip 套件、ffmpeg、faster-whisper、快取、`youtube`／`gemini` 金鑰在各裝置 | 每台各自 `--with-video`（pip）＋裝 ffmpeg；金鑰同上 |
| Claude 記憶（auto memory） | 各裝置 `~/.claude/projects/<由專案路徑產生的名稱>/memory/`（`MEMORY.md` 索引＋各條記憶檔） | **不會**：官方文件寫 auto memory 是 machine-local、不同步到其他電腦，資料夾名稱由 repo 在磁碟上的路徑決定（https://code.claude.com/docs/en/memory）。要每台都生效的規則寫進專案 `CLAUDE.md`／交接紀錄（會跟著 git）；要搬記憶就把整個 memory 資料夾複製到新電腦同一個專案路徑對應的資料夾（路徑不同名稱就不同，〔未實測〕） |

## 新裝置步驟
0. **最省事（Windows）**：到 [Releases](https://github.com/hj110b13-Andy/claude-dev-system/releases/latest) 下載 `claude-dev-system-settings.exe` 開啟，在視窗裡勾選、填金鑰、按套用；仍需先裝 Python ≥3.10 與 Claude Code（環境區有下載按鈕）。不想用 exe 再走 1～4。
1. 安裝 Python ≥3.10、git、Claude Code（並登入）。
2. `git clone https://github.com/hj110b13-Andy/claude-dev-system.git ; cd claude-dev-system`（公開 repo，2026-10-31 起）
3. `python installer/install.py check` → `install --with-web --with-video` → `verify`（Windows 用 `py -3`）。金鑰（`cwa`、`moenv`、`openaq`、`tdx_id`、`tdx_secret`、`tavily`、`youtube`、`gemini`）在這台另外 `install.py web --key …`；影片要另裝 ffmpeg（與選用的 faster-whisper）；Claude in Chrome 要裝擴充並打 `/chrome`。完整的選用決策清單見 README「新裝置安裝流程」。
4. 重開 Claude Code。
5. 有需要的專案（例如 Stock-web）另外照該專案的新裝置文件設定專案專屬項目（task-board mod 與 board_server 在該專案 `tools/claude-setup/`、專案 hook）。
6. 舊電腦的 Claude 記憶不會跟過來（見上表）：重要的使用者偏好與待辦，確認已寫在各專案 `CLAUDE.md`／`PROGRESS.md`，或把 `~/.claude/projects/*/memory/` 複製過去。

## 整個工作區搬到新電腦（讓新電腦和舊電腦一致）

上面是本系統自己的安裝；下面是「一台電腦上放很多專案」時，每個專案 clone 之外還要做的事。各專案自己的步驟寫在該專案的文件（`README.md`、`CLAUDE.md`、`docs/SETUP-NEW-DEVICE.md` 之類），這裡只列跨專案、電腦層級的項目。

1. **電腦層級**：裝 Git、Python、Node.js（有 Node 專案才要）、VS Code＋Claude Code 擴充、Chrome＋Claude in Chrome 擴充；`git config --global user.name／user.email` 設成跟舊電腦一樣；`gh auth login` 登入 GitHub（之後 git push 不會一直跳帳號選擇）。
2. **本系統**：照上面「新裝置步驟」裝好並 `verify`，金鑰在這台另外設定。
3. **列出並 clone 自己的專案**：`gh repo list <帳號> --limit 100` 列出所有 repo，逐一 `git clone https://github.com/<帳號>/<repo>.git "<工作區>\<資料夾名>"`；資料夾名稱要跟舊電腦一樣（專案文件、記憶匯出、腳本常寫死路徑）。放在**另一個 GitHub 帳號**的 repo 用該 repo `CLAUDE.md` 寫的 SSH 別名 clone（要先放好那個帳號的 SSH 金鑰、設 `~/.ssh/config`）。
4. **只在舊電腦、不在 GitHub 的東西要手動複製**（隨身碟或雲端硬碟）：
   - 刻意不推 GitHub 的本機 repo：整個資料夾（含 `.git`）複製過去。
   - 各專案被 gitignore 的金鑰檔（`.env`、`.env.local`、`.dev.vars` 等）：照各專案文件重新取得或從舊電腦複製，不要經過聊天或公開位置。
   - 各專案的大型本機資料（例如回測快取）：照該專案文件從 Release 下載或從舊電腦複製。
5. **工作區的專案自動化設定**：放很多 repo 的工作區根目錄、以及只拿來開一般對話的資料夾，各自要有 `.claude/dispatch-config.json`，否則 hook 會把它們當成專案、一直提示立規矩與盤點。內容：
   ```json
   { "projectAutomation": { "autoInit": false, "autoAudit": false, "staleFiles": 0 } }
   ```
   hook 只讀「當下資料夾」的這個檔，不會往上層找，每個要排除的資料夾都要各放一份。
6. **Claude 記憶**：本機記憶不跨電腦（見上表）。各專案已匯出的記憶在該專案 `docs/claude-memory.md`，`CLAUDE.md` 有一行指引，新電腦的 Claude 會自己讀；舊電腦之後新增的記憶，換電腦前請 Claude「重新匯出記憶到 docs/claude-memory.md」。
7. **各專案的本機排程與開機啟動**（Windows 工作排程器、`Startup` 資料夾的啟動檔）不會跟著 git：照各專案文件在新電腦重建（例如有的專案在 `docs/SETUP-NEW-DEVICE.md` 列了排程與啟動檔內容）。
8. **最後在每個專案裡**跟 Claude 說「這是新電腦，照文件幫我設定好」，它會照該專案文件補齊並驗證。

## 平台
- Windows：已實測（Windows 11、Python 3.14、Claude Code 2.1.296）。hook 指令以 Git Bash 執行，結尾 `# claude-dev-system` 為註解。
- macOS／Linux：路徑邏輯（`~/.claude`、`CLAUDE_CONFIG_DIR`、正斜線路徑）已寫好，**未實機驗證**（單元測試 2026-11-12 起在 GitHub Actions 的 ubuntu-latest、macos-latest 通過）。首次使用請跑 `python3 -m unittest discover -s tests -v` 與 `verify` 並回報結果。
