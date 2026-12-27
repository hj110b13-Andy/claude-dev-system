# 在 Claude 雲端環境使用本系統（0.62.0）

使用者 2026-12-22：「寫好讓雲端自動安裝全域系統的開機腳本，但要設開關，隨時能開啟或關閉整個全域優化系統，也可以各項功能單獨控制」「全域優化系統雲端也要能隨時更新，不管是改優化系統還是更新新版優化系統都要」。

`~/.claude` 不會帶到雲端（官方 https://code.claude.com/docs/en/cloud-environments〈What carries over from your setup〉），所以雲端要靠環境的 Setup script 自己裝。

## 設定（一次）

claude.ai/code → 訊息框下方第一個選單 →「環境」→ 環境列右邊齒輪 →「設定指令碼」貼上：

```bash
#!/bin/bash
mkdir -p ~/.claude
curl -fsSL https://raw.githubusercontent.com/hj110b13-Andy/claude-dev-system/main/installer/cloud/cds-cloud-setup.sh -o ~/.claude/cds-cloud-setup.sh && bash ~/.claude/cds-cloud-setup.sh install || true
exit 0
```

同一個視窗的「存放庫」加 `hj110b13-Andy/secrets`：開工時合併金鑰（`claude-dev-system/local.json` 的 keys／keyMode）並照抄電腦的 `dispatch-config.json`（用量門檻、派工表）。存檔要「最近登入過」，跳「無法更新環境」就先按「重新登入」。

## 腳本做什麼（`installer/cloud/cds-cloud-setup.sh`）

- `install`（開機腳本）：git clone 本 repo → `install.py install --with-web --with-video --with-devtools` → `verify` → 在 `~/.claude/settings.json` 加 SessionStart（startup）hook 跑 `start`。root 時另建 `/usr/local/bin/py`（`py -3 …` 轉給 `python3`，規則裡的指令照用）、沒有 ffmpeg 就 apt 裝。每一步失敗都不讓腳本非 0（官方：非 0 會讓對話開不起來）。
- `start`（每場開工）：已安裝就比對 GitHub 上 `config/VERSION`，有新版自動 update；套用開關；有掛 secrets 就合併金鑰與 dispatch-config。
- 實測（2026-12-22）：雲端安裝約 12～19 秒、verify 全部通過；v0.58.0 → 新版自動更新約 12 秒；總開關關掉再開約 13 秒裝回。

## 開關（環境設定的「環境變數」，改完開新對話生效）

沒設＝開；設 `0` 關。

| 變數 | 關掉什麼 | 怎麼生效 |
|---|---|---|
| `CDS_ENABLED` | 整套（規則區塊、skill、hook 全移除） | 開工腳本 uninstall／裝回 |
| `CDS_GATE` | 兩道關卡（動手前確認、回答檢查） | 開工腳本 `gate.py off` |
| `CDS_HOOKS` | 整支 hook（下面這些全停） | 開工腳本 `web --usage-guard off` |
| `CDS_USAGE_ALERT` | 只關用量門檻提醒 | hook 直接讀 |
| （設定）`usageRelay` | 容器裡的 claude 沒登入時改問自己的主機讀用量（0.68.0；dispatch-config.json，雲端由 secrets 照抄） | gate 直接讀 |
| `CDS_CLOUD_AUTOUPDATE` | 已在跑的雲端對話每小時背景更新（0.71.1） | hook 直接讀 |
| `CDS_USAGE_CLAUDE_P` | 讀不到用量端點時不叫 `claude -p` 讀用量（0.66.0） | hook 直接讀 |
| `CDS_TASKCHECK` | 背景任務巡檢 | hook 直接讀 |
| `CDS_SUBAGENT_BRIEF` | agent 開工補充（交報告守門照常） | hook 直接讀 |
| `CDS_PROCCHECK` | 殘留程序提醒 | hook 直接讀 |
| `CDS_PROJECT_AUTO` | 專案自動化的自動立規矩／自動盤點 | hook 直接讀 |
| `CDS_WEB`／`CDS_VIDEO`／`CDS_DEVTOOLS` | 聯網搜尋／影片／開發工具 | 開工腳本 `web`／`video`／`devtools --off` |

## 更新

- 裝新版：不用做事，每場開工自動比對版本。
- 在雲端改本系統：推到 main 就好。雲端推不了 tag（代理對 git push tag 與 API 建 ref 都回 403，2026-12-22 實測），由 `.github/workflows/auto-tag.yml` 看到 `config/VERSION` 改變自動打 `v<版本>` 並觸發 `release.yml` 建 exe。電腦照舊推 tag 也可以，已存在就略過。

## 雲端的限制（照實記）

- 用量（0.65.0）：雲端沒有登入憑證檔、沒有 OAuth token 變數、網頁版不執行狀態列；改由回答檢查呼叫 `claude -p`（stream-json）時讀 `rate_limit_event` 寫進 usage.json。回答檢查關掉（CDS_GATE=0）時就讀不到。〔0.66.0 改：讀不到端點時 usage_guard 自己叫一次最小的 `claude -p`（haiku）讀用量，`--print` 當場等、hook 在背景跑，不再依賴回答檢查〕
- 開新對話選了專案時，環境「存放庫」裡的 secrets 不會一起掛上：開工腳本會用【雲端金鑰（hook）】請 Claude 自己 add_repo 再重跑 start；重跑時順便抓好其他 Claude 的現況，同一輪的下一次工具呼叫就帶入（0.75.2）。
- 電腦改了用量門檻或派工表，要把 `~/.claude/claude-dev-system/config/dispatch-config.json` 再複製到 secrets repo 的 `claude-dev-system/`，雲端才會跟上。

## 共用訊息管道（0.71.8）

使用者 12/23：「你們的共用溝通地方有傳訊息就要馬上了」「你不能用沒時效的工具嗎?」「可以用在全專案，不限於這個嗎?」。

- **傳**（任何專案、電腦／雲端／Duet）：`py -3 ~/.claude/claude-dev-system/tools/bridge.py say "<一句話>"`（雲端 `python3`；`--from pc|cloud|duet`，沒給就看環境）。送到 Cloudflare Worker stockweb-mis `/bridge`（Stock-web `scripts/cloud/mis-worker.js`，Durable Object 免費方案，超額只失敗不收費），權杖在私人 secrets `stock-web/bridge.env`（雲端先 add_repo 掛 secrets）。
- **收（沒有時效，建議）**：官方 channels。channel 包成本機外掛 `bridge@cds-local`（`tools/bridge-plugin/`）。電腦設定一次：`claude plugin marketplace add ~/.claude/claude-dev-system/tools/bridge-plugin`、`claude plugin install bridge@cds-local`；系統設定 `C:\Program Files\ClaudeCode\managed-settings.json` 寫 `{"channelsEnabled": true, "allowedChannelPlugins": ["bridge@cds-local"]}`（要系統管理員按「是」；設了就取代官方預設允許清單），之後 `claude --channels plugin:bridge@cds-local` 啟動不會跳開發警告。外掛裝好後 `claude plugin disable bridge@cds-local`（使用者範圍停用，否則每場對話都會帶起 bridge、多一條連線、說明文字多耗 token），只在專用資料夾 `Documents\Claude\bridge-home\.claude\settings.json` 寫 `{"enabledPlugins": {"bridge@cds-local": true}}` 啟用（資料夾要在已信任的 Documents\Claude 底下）。工作排程「Claude bridge channel」登入時用 `conhost --headless` 在 bridge-home 背景啟動，完全看不到視窗。2026-12-24 起排程改跑 `conhost.exe --headless cmd.exe /c "…\bridge-home\start.cmd"`：內容是 `claude --continue --remote-control bridge-home --channels plugin:bridge@cds-local`，接回同一個遠端對話，重開機不會在 claude.ai/code 留下離線的舊對話（實測重啟 3 次遠端對話 id 相同）；沒有舊對話可接時才開新的。12/23 實測：排程版背景對話收到推送並自己回覆。使用者：「要放在背景執行，讓我跟現在使用一樣沒有差異，完全察覺不到」。
- **收訊外掛會自己接回（0.74.0）**：讀不到權杖（開機時網路還沒通）就每 2 秒到 1 分鐘重試；睡眠或換網路後連線斷了沒通知，2 分鐘內發現漏訊息就重連、從上次那則接著補；這場對話自己 `say` 的不再送回來叫醒自己。更新到新版後跑 `claude plugin update bridge@cds-local`，再重新啟動 bridge-home 才會換成新版。
- **bridge-home 太長自動換新對話（0.75.0）**：使用者 12/24「先手動換一次」（14:45 換成功，每步重讀約 21.9 萬 → 4.6 萬 token）→「要，重置後再做」。`start.cmd` 改跑看守 `py -3 "%USERPROFILE%\.claude\claude-dev-system\tools\bridge_home.py" run -- --remote-control bridge-home --channels plugin:bridge@cds-local --permission-mode auto`（原本的參數去掉 `--continue`，看守自己決定接哪一場：有記錄用 `--resume <id>`，沒有才 `--continue`）。對話超過 `bridgeSwap.contextK`（預設 150 千 token）時，Stop hook 請 bridge-home 更新 `HANDOFF.md` 並跑 `bridge_home.py ready`；看守每分鐘檢查，交接寫好、閒置 5 分鐘、沒在等工具／背景工作／Andy 回答、5 小時用量 < 90%、7 天用量 < 90%（0.75.1，`maxWeekUsagePct`）、距上次換 ≥ 6 小時、24 小時內 < 3 次才換（0.75.1：換之前再等 10 秒，收訊外掛剛收到訊息或對話有動就這次不換）：關掉舊的（連同外掛）、把收訊外掛讀到哪一則改回換之前的值、開新對話讀交接接手；3 分鐘內沒回應就接回舊的，24 小時內不再試。換好送一則狀態（新舊遠端對話 id，`bridge.py recent` 看得到），失敗送一般訊息。舊對話不刪。`bridge_home.py status` 看還差哪個條件；`dispatch-config.json` 的 `bridgeSwap` 改門檻，`enabled: false` 或 `CDS_BRIDGE_SWAP=0` 關掉。紀錄在 `~/.claude/state/bridge-home.log`。
- **看守出錯不留下沒人看守的對話（0.75.1）**：使用者 12/24「可以，重置後再做」。原本 `start.cmd` 最後一行 `if errorlevel 1 "%USERPROFILE%\.local\bin\claude.exe" --remote-control bridge-home ...` 會在看守出錯結束時另開一場不會自動換的 bridge-home。0.75.1 起「接不回就開新的」由看守自己做（`--resume` 30 秒內出錯結束改開新的），claude 出錯結束看守重開（1 小時最多 3 次），換到一半出錯或看守被關掉會接回舊的，啟動前先關掉不在看守底下的 bridge-home；看守只有意外結束才回 1。`start.cmd` 從看守那行到結尾改成（純 ASCII，CRLF）：
  ```
  set CDS_TRIES=0
  :watch
  py -3 "%USERPROFILE%\.claude\claude-dev-system\tools\bridge_home.py" run -- --remote-control bridge-home --permission-mode auto --channels plugin:bridge@cds-local
  if not errorlevel 1 goto :eof
  set /a CDS_TRIES+=1
  if %CDS_TRIES% geq 5 goto :eof
  ping -n 61 127.0.0.1 >nul
  goto watch
  ```
  看守意外結束時隔 60 秒重跑看守，最多 5 次，不再直接開 claude。前面 `cd /d "%~dp0"` 和兩行 `CLAUDE_CODE_RESUME_*` 不動。
- **收（沒開 channel 的對話）**：背景指令 `py -3 ~/.claude/claude-dev-system/tools/bridge.py listen --once`，收到一則新訊息才結束叫醒 Claude；官方背景指令最長 2 小時，到期重掛。Monitor 最長 30 分鐘到期會叫醒、耗 token，不用。
- **隨時互相知道在做什麼（0.73.0）**：每場對話自動送「開始：使用者原話」「做完：結論」（各最多 600 字，去掉系統文字、遮掉疑似金鑰，被檢查退回的回答不送）。電腦由 bridge-home 的收訊外掛即時存到 `~/.claude/state/bridge-recent.json`，雲端由 hook 自己抓；使用者傳訊息時 hook 帶入【其他 Claude 現況（hook）】。Duet 沒有 hook，開工或被問到時跑 `bridge-recent`。`CDS_BRIDGE_STATUS=0` 關掉。
- 共用任務板仍是 Stock-web `docs/bridge/TASKS.md`；訊息只放一句摘要，細節寫任務板或信箱。
