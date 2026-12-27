# claude-dev-system 交接紀錄

## 2026-12-01：0.40.2 與 0.41.0（免費工具調查；接上 grep.app、markitdown、LSP 外掛）

- 使用者：「你再多方管道幫我找找有沒有更多能使用的API或MCP等各式工具……只要不須付費就都可以」→「重複的也可以找……在原本的不夠用時，能夠替代」→「先把不用金鑰的 grep.app、markitdown、LSP 外掛接上，然後一樣用在exe裡，也把還沒用但有查到的也都記錄下來，下次不同裝置或對話也能繼續做。」
- 0.40.2（已發布）：Tavily 免金鑰月額度用完回 `monthly_cap_reached_bonus_eligible`，websearch 沒判成限流 → 修。
- 0.41.0：grepapp 來源＋開發工具元件（見 CHANGELOG）。本機已實際裝好：pyright、typescript-language-server（npm）、兩個 LSP 外掛、markitdown 0.1.9、官方市集。
- **下一步**：`docs/tool-candidates.md`「待接」表——使用者註冊 Jina／Linkup／LangSearch／Serper／Hugging Face 金鑰後逐一接進 websearch.py 當備援並實測；Jina 免金鑰的 read_url 已接（0.74.0）。

## 2026-11-30：0.40.0 已發布（送出前檢查只送關鍵句＋查證評測）

- 使用者：「主要成本來源還能在盡可能不失品質的情況下減少嗎?」→ 提 5 項 →「好，先做第 1 項並跑評測」。
- 已改（未 commit）：`tools/answer-check.py --excerpt`（摘錄模式不套 SG_MIN_ANSWER）、hook CHECK_CMD 與提示改「只貼含年份／數字／來源連結／建議的句子」、core.md／workflow.md 同步、`tests/test_hooks` 加 1 項。
- 評測：舊 fact_eval.py 遺失（放暫存資料夾），重建 `evals/fact_eval.py`＋`evals/fact-questions.json`（10 題，答案已查證）。數字不能和 11-29 舊題組直接比。
- 結果（已發布 0.40.0）：答對 10/10 對 10/10；token −6%、輸出 −17%、費用 −4%、秒數 −9%、送檢查字數 −31%（數字見 CHANGELOG 0.40.0，原始結果 evals/results/）。用量 96% 收尾。
- 下一步候選（待使用者決定）：第 2 項 websearch 結果縮短（要用 evals/fact_eval.py 評測抓整頁次數）；評測只跑 1 次，可加跑幾次看波動。

## 2026-11-30：v0.39.3 已發布（舊安裝程式套用新版的偵測與自動修復）

- 使用者：「看起來沒有照建議設定，這有在預期內嗎?」——設定視窗 claude.ai 同步 skill 全是「完整」。根因：0.38 前的 exe 一鍵更新到 0.39.2，用內建舊碼套用 → 沒寫 skillOverrides、manifest schema 3，verify 仍全過。本機已用新版 `update` 補上（12 項 name-only）。
- 使用者：「好，加那個檢查並發新版」→ manifest 記 `installerCode`；`commands.stale_apply` 給 verify 列 ❌；設定視窗開窗偵測到就自動重新套用。刻意不升 MANIFEST_SCHEMA（升了 0.39.1／0.39.2 exe 讀 manifest 會 RuntimeError）。
- 順修：`test_v028.VerifyGate` 原本讀真機記憶體（本機可用 2.85 GB < 3 GB 時 3 項失敗），改替身。
- 注意：GitHub 主線是 `main`，本機 `master` 已過時（停在 0.32.0）；之後在 `main` 上工作。這台沒裝 `gh`，Release 用 GitHub API 確認（exe＋.sha256 都在、release-exe 與 tests 都 success）。

## 2026-11-25：v0.30.1～v0.31.1（長結果不漏看、截斷守門、設定視窗文字、call 免費優先）

- 使用者問「每個都有確認過會先用免金鑰版，然後不能用時會切換到金鑰版了嗎?」→ 實測（真的連線）：正常時 parallel、exa、firecrawl、context7 用免金鑰，tavily 因免金鑰當日額度已用完而真的換成 tavily-key；把免金鑰版模擬成限流時，5 家的 search、fetch（4 家）、call context7 全部自動換成對應 -key 且金鑰版真的回結果。deepwiki、mslearn 沒有金鑰版，限流就失敗（預期）。
- 第 3 項（規則檔依修改時間重讀）查證後不建議整份重新注入（CLAUDE.md 本來就只在對話開始讀一次、之後走快取；hook 注入不省 token 且壓縮時會被摘要掉）；使用者同意做小版本 → v0.32.0【規則已更新（hook）】已發布（改過 CLAUDE.md 下一則提示提醒 Read 新版，每次修改一次，壓縮／接續重設）。

## 2026-11-25：v0.29.0／v0.30.0 已發布（搜尋類 MCP 改成 websearch.py）

- 0.29.0：tools/websearch.py＋skill cds-websearch（與 MCP 並存）。0.30.0：web-quick 工具對照改指向腳本；使用者選「全部 12 個都拿掉」→ local.json `webTransport`（預設 script），`install.py web --web-transport mcp` 可改回。
- 比較（3 題 × 1 次，medium）：只用 MCP 6/6、628,879 token、$1.10；腳本（規則改後）6/6、501,644、$0.86。本機拿掉後每請求 41,657 → 34,492。
- tavily 免金鑰：要 header X-Tavily-Access-Mode: keyless（安裝器本來就有帶）；額度用完回 200＋daily_cap_reached，腳本以內容判斷。
- 已知未做：設定視窗聯網區文字仍寫「MCP 已註冊／未註冊」；selftest 只改了 expect，沒有整套重跑（要花 11 場對話額度）。

## 2026-11-25：搜尋類 MCP 改「用到才呼叫」的可行性（使用者：「擋掉搜尋類 MCP這部分，有辦法不要看專案擋掉，而是要用到搜尋類時再呼叫嗎?」→「你查證可行性」）

- 原型：scratchpad/websearch-proto/mcpcall.py（只用標準庫的 MCP Streamable HTTP 客戶端：initialize → initialized → tools/list／tools/call，JSON 與 SSE 都解）。
- 實測 12 個本系統註冊的伺服器：11 個直接可用——parallel、exa、firecrawl（免金鑰）與 parallel-key、exa-key、tavily-key、firecrawl-key（金鑰從 ~/.claude.json 的 url／headers 帶），搜尋 0.7～2.7 秒、抓整頁 0.5～3.7 秒，結果含正確內容；context7、deepwiki、mslearn 也可用。
- 唯一不行：tavily 免金鑰版回 HTTP 401（推測要 Claude Code 代辦的 OAuth，腳本拿不到，未查證）。
- 注意：firecrawl_scrape／tavily_extract 一頁回 21～30 萬字，腳本要存檔、只印摘要（現在經 MCP 會整包進 context，換成腳本反而能省）。
- 待使用者決定是否實作（見回覆的方案）。

## 2026-11-25：省 token 試設驗證（使用者選「先驗證再決定」；5 小時用量 97% 收尾，還沒做成功能）

- 試設：scratchpad/overhead/trial/.claude/settings.local.json＝deniedMcpServers 擋 exa、tavily、parallel、firecrawl（含 -key，8 個）＋skillOverrides 把 claude.ai sync 的 13 個 skill 設 "name-only"。依據：settings-reference「deniedMcpServers … Entries from every file merge into one denylist」、skillOverrides「name-only: Claude sees the skill by name without its description」。
- 結果：每個請求 41,657 → 33,897（−7,760，約 19%），跑兩次相同。/context：MCP server instructions 4.5k→3k、Skills 5.9k→2.9k，但 System tools 9.9k→13k（MCP 少了以後部分內建工具不再延後載入），API 實量仍淨省 7.8k。
- 功能：「幫我做 3 頁 PowerPoint」兩邊都沒自動叫 pptx skill（原本就不會，改用 Bash＋Write 自己做）；明講「用 pptx skill」兩邊都叫得到 anthropic-skills:pptx。name-only 在這個例子沒看到功能損失（各 1 次）。
- 下一步（待使用者決定）：①做成指令，在指定專案寫這份 settings.local.json（可還原）②要不要也對全域套 skill name-only ③發現：原本設定下 Claude 做 PPT 也不會自動用 pptx skill，可能值得在規則提醒。

## 2026-11-25：v0.28.1（小修只驗證一次、medium 重跑評測）

- 使用者：「先做『小修只驗證一次』『用 medium 重跑評測』這兩個就好了」。claude.ai 連接器（Claude Docs）不關、5 個內建 skill 不動。
- medium 結果：token 1.63 倍、時間 1.04 倍、5/5 對 5/5（high 那輪 1.98 倍、1.21 倍）。報告：scratchpad/coding-eval-medium/reports/coding-eval-20261125-133350.json。
- 結論：使用者平常的 medium 下，裝了系統幾乎不多花時間，token 多約六成，多出的是每個請求的固定開銷（見下一節）。小修規則的效果只有 1 筆、和 effort 混在一起，還不能下結論。

## 2026-11-25：固定開銷拆解（使用者「好，繼續做下一步」）

同一句「只回答 OK」、opus／effort low、只一輪、不在專案資料夾（hook 沒注入任何東西，rule-hits.log 沒有紀錄）。每個 API 請求送出的 context（input＋快取建＋快取讀）：
- safe-mode（什麼都不載）22,490（跑 2 次相同）
- ＋全域 CLAUDE.md（append-system-prompt 量）27,232 → CLAUDE.md 約 4,742（5,373 字）
- 不載 MCP、不載 skill 31,214；不載 MCP、載 skill 32,522 → skill 清單約 1,308
- 只載本系統的 7 個免金鑰 MCP 36,672（2 次相同）→ 約 4,150
- 載本系統全部 12 個 MCP（多 5 個 -key 版）39,865（2 次相同）→ -key 重複註冊約 3,193
- 完整（再加 claude.ai Docs 連接器，不是本系統的）37,862～41,564，差異來自每次連上的伺服器數不同（工具 100～105 個）
- 剩約 4,000 說不出來源（31,214 − 22,490 − 4,742）：safe-mode 另外關掉的東西（auto memory 等），未查證。
結論：每個請求比 safe-mode 多約 1.7 萬：CLAUDE.md 27%、免金鑰 MCP 24%、-key 重複 18%、skill 8%、不明 23%。
- **更正（同日，`claude -p /context` 官方估算，用 Python 呼叫避開 Git Bash 路徑轉換）**：上一句的「skill 8%、不明 23%」不準——`--disable-slash-commands` 那組沒把 skill 關乾淨。/context 逐類：safe 17.7k → full 28.4k（+10.7k）＝Memory files（CLAUDE.md）+4.8k、MCP server instructions +4.5k、MCP tools（只有 Claude Docs 8 個是完整載入）+0.7k、Skills +3.6k（cds 10 個約 450；**claude.ai sync 13 個約 3,200**：docx、pdf、pptx、xlsx、docs、built-in-browser、chrome-browser、computer-use、deep-research、google-workspace、import-memory、morning、skill-creator）、System prompt +0.8k、System tools −3.7k（部分內建工具改延後載入）。API 實量差 15.4k～19k，比 /context 多的 5k～8k 推測是延後工具名稱清單與每輪提醒（未查證）。
- 更正：docx／pdf／pptx 不是 Claude Code 內建，/context 標示來源是「claude.ai sync」。claude.ai 帶來的部分（sync skill 約 3.2k＋Claude Docs 約 0.7k）不是本系統造成，舊結論高估了本系統的開銷。輸出檔：scratchpad/overhead/context-safe.txt、context-full.txt。量測腳本在 scratchpad/overhead/（measure.py、measure2.py）。
- 決策：2026-11-25｜-key 版維持與免金鑰版並存｜使用者選「維持兩版並存」｜多出約 3,200／請求，多為快取讀取；金鑰額度只在免金鑰版被限流時才用。

## 2026-11-25：v0.28.0 已發布（Release 兩個附件已確認；語言、精簡來源格式、改動分級、驗證守門、寫程式對照評測）

- 使用者原話：「在寫程式上，有無安裝該專案的優化系統會有甚麼差異?」→「那你有建議要再怎麼優化這部分嗎?讓耗時、效能、品質、精確取一個平衡」→ main 提 5 項 →「好，可以」；另提「無論思考、回覆都統一要繁體中文」「這些部分可以不用一直顯示，等到使用者特別提到在列出來就好」「引用原文時，也要再加上這段原文的整理後的意思，用繁體中文寫出來」。問答：來源顯示選「行內短連結」；對照評測選「做小規模版」（5 題、裝與不裝各 1 輪）。
- main 已做（未 commit）：core.md 加「語言」「依改動大小分級」、先找現成做法限中改以上；web-sources.md 第 7 節改精簡格式（原條文移成「使用者要求才展開」）；web-quick／core-detail／workflow 同步；hook 新增驗證守門 verify_guard（專案 verifyGate.command）、查證／建議守門訊息改新格式、派工補充加思考語言；settings_ops.HOOK_TIMEOUTS Stop=180 秒；`install.py web --language`（commands.set_language，解除安裝只移除本工具寫的值）；selftest.json 拿掉「查證過程」期望；tests/test_v028.py 13 項。
- 派出 agent（opus／high）：建 `install.py coding-eval`（config/coding-eval.json、installer/cds/codingeval.py、tests/test_codingeval.py）並實跑 5 題 × 2 條件；不 commit，由 main 核對後 commit。
- 第 4、5 項（使用者「好」）：core.md 六條縮短、原文逐字進 core-detail.md（progress-diff 0 句遺失，12,931→11,550 位元組）；hook 所有輸出走 `_emit` 並記 state/rule-hits.log，新工具 tools/rule-stats.py。教訓：Bash 工具的 heredoc 會把 `\n` 變成真的換行，含跳脫字元的程式碼改用 Edit 或 chr()。
- 第 1 項完成：agent 報告核對過（重算原始 JSON：token 1,519,961 對 768,444＝1.98 倍、秒數 300 對 232、隱藏測試 5/5 對 5/5，與報告一致；`claude --help` 確有 --safe-mode）。下一步候選：with 條件每場多 2～3 萬 token 的固定開銷，推測主要是 13 個 MCP 伺服器的工具定義（with 99～109 個工具、without 31 個）＋skill 清單，未拆開量；selftest 也改用 clean_env()。
- 還沒做：設定視窗（gui）沒有語言選項，只有指令；VERSION／CHANGELOG／README、update＋verify、push、tag、Release 等 agent 回來一起做。
- 決策：2026-11-25｜分級門檻（1 檔／30 行、2～5 檔、>5 檔）先用自己定的值｜沒有現成研究給門檻｜官方只說超過「a couple of files」先用 plan mode（support.claude.com 14553240），待 coding-eval 校正。
- 決策：2026-11-25｜思考語言只能靠規則｜官方 language 鍵只管回覆｜settings-reference「instruction to always respond in that language」，沒有控制思考的設定。

## 全方位健檢（2026-11-11 22:1x 開工、2026-11-12 23:4x 完成並發布 v0.27.0）

**結果**：五個階段都做完。問題 116 條（P1 17、P2 43、P3 56）：修 108、依判斷不改 5、部分處理 3；測試 187 → 488 項、覆蓋率 61% → 72%；CI 改成每次 push 跑 Windows 的 Python 3.10／3.12／3.14（ubuntu、macos 手動觸發，2026-11-12 第一次全過）。本機已 `update` 到 0.27.0、`verify` 49 項全 ✅；update 前後 settings.json 只差 PostToolUse 的 matcher 多了 Monitor。完整內容：`PROJECT-AUDIT-REPORT.md`（逐條）、`PROJECT-STATUS.md`（狀態與限制）、`docs/PROJECT-ISSUES.md`（還開著的 7 條）、`docs/ARCHITECTURE.md`、CHANGELOG 0.27.0。

**還沒做的（都要人來做或決定，寫在報告 F 節）**：
- 開一次設定視窗實際點一輪（數值填錯的提示、套用失敗不關窗、開窗自動檢查 exe）：視窗層的改動只有邏輯測試與讀碼，沒有開視窗看過。
- 另一台裝置更新到 0.27.0：先 `update` 再 `verify`（那台家目錄若是 8.3 短檔名，順序反過來會多看到 hook「異常」）。
- `--usage-guard off` 現在明寫是關掉整支 hook；如果要的是「只關用量提醒、其他守門照常」，那是新功能、要另外做。
- `%TEMP%` 裡健檢留下的 `cds-audit-*`、`fixhook-*` 等暫存資料夾（agent 的清理指令被擋）：`py -3 ~/.claude/claude-dev-system/tools/cleanup.py` 看清單。
- 還開著的技術債：四個大檔沒拆、三份設定讀取沒合併、視窗層與影片連網路徑沒有自動化測試、macOS／Linux 沒有實機驗證（`docs/PROJECT-ISSUES.md`）。

**驗證方式**：`py -3 tools/resgate.py run --desc "全套測試" -- py -3 -m unittest discover -s tests`（488 項、略過 3）；`py -3 installer/install.py verify`；推到 `ci/all-os/<名稱>` 分支看五個環境的 CI；`gh release view v0.27.0` 確認 exe 與 .sha256。

決策：2026-11-12｜視窗、工具甲、工具乙三個修正工作中途從 opus 改派 sonnet／high｜規格已逐條寫死、5 小時額度兩度用盡（同時還有 Stock-web 的對話在消耗）｜三個分支都一次做完、全套測試通過；之後由一個 opus agent 獨立審查整批修改，找到 7 條（4 條在這三個分支、3 條在別處）。
決策：2026-11-12｜三份設定讀取（procs／resgate／hook）不合併｜hook 的測試靠改模組常數隔離、另兩支讀環境變數，硬合併會讓測試隔離失效｜`PROJECT-AUDIT-REPORT.md` TA-20。

### 過程紀錄（以下是做的當下寫的，原文保留）

**交辦**：使用者要求照 `C:\Users\88691\Documents\Claude\1.Cross-Project-Resources\專案全方位深度健檢與最終完善.txt`（404 行）對這個 repo 做完整健檢並修到完。使用者原話：「這一路都無視用量守門與額度警告等等，直到做完前都不要中斷也不要停下來，如果到用量上限，就設排程等用量重置後立馬接著做。」「開始動作後就不要再詢問我任何問題，一路全部做到完。」

**採用的預設（已告知使用者）**：範圍只有這個 repo；改完照 repo 規則升版、commit、push、發 Release；重整決定＝不做大規模重構（健檢文件：「避免不必要的大規模重構」），只做針對性修正。

**使用者 2026-11-11 22:3x 追加授權（原話）**：「檔中要先取得同意的項目（不可逆刪除、安全設定等），全部我都授權你可以直接改動，能改動就改動，不要只是紀錄而已。」→ 健檢文件裡「先取得同意再執行」的項目直接做（原本的預設是只記錄不做，已作廢）；刪除前仍先確認 git 可回復或另存備份。

**排程（只活在這場對話）**：巡檢 `ac36987f`（每 15 分）、接續健檢 `8a7bce27`（每 30 分，用量重置後自動接著做）。全部做完要 CronDelete 兩個。（發布後已刪。過程中 5 小時用量共撞上限 5 次，都由接續排程在重置後接著做。）

**基準（改之前）**：v0.26.1、工作樹乾淨、`py -3 -m unittest discover -s tests` 187 項通過（輸出存 scratchpad `baseline-tests.txt`）；盤點 `docs/PROJECT-INVENTORY.md`（原始碼 19、測試 9、腳本 9；循環依賴 0；單檔 >800 行 4 個）。

**階段狀態**（做完一個改一個）：
- 第一階段 全面健檢與問題盤點：**完成（2026-11-12 01:4x）**——6 個唯讀稽核 agent 共交回 101 條（文件 22、工具乙 18、視窗與發布 12、工具甲 21、hook 13、安裝器 15；P0 0、P1 13、其餘 P2／P3），加上 main 自己確認的 4 條（還原備份、web 備份不修剪、CI 的 Node 20 警告、平常 push 沒有 CI）。agent 寫報告檔被執行環境擋下，改由 main 把六份報告存成 scratchpad `main/findings-{docs,tools-b,gui,tools-a,hook,installer}.md`（**這六個檔是第二階段的依據，壓縮後先讀它們**）；重現腳本在 scratchpad `audit-*/`。覆蓋率基準：整體 61%（`main/cov-report.txt`；install.py 0%→已補 `tests/test_cli.py` 13 項、gui.py 0%、tools/video.py 9%、moduleInventory.py 0%、procs.py 52%、checks.py 23%）。
  - main 已實跑確認「還原備份」問題：update 超過 10 次後、或安裝前沒有 settings.json 時，`uninstall --restore-backup` 會把 7 條指向已刪腳本的 hook 寫回 settings.json（`main/repro_restore_backup.py`、`repro_restore_backup2.py`）。
  - 已查證：GitHub Actions 最新大版 checkout v7.0.1、setup-python v7.1.0、upload-artifact v7.0.2、action-gh-release v3.0.4（`gh api repos/<repo>/releases/latest`，2026-11-12）；最近一次 Release 執行有 Node.js 20 淘汰警告。vermin 靜態檢查最低 Python 3.10 成立、沒有 3.12 專屬 f-string 寫法。
  - 原紀錄（開工時寫的）：6 個唯讀稽核 agent（hook／安裝器核心／視窗與發布／工具甲／工具乙／文件規則一致性），報告寫在 scratchpad `<代號>/findings.md`；main 同時細讀安裝器核心與規則。
  - 6 個 agent 的任務代號：audit-hook、audit-installer、audit-gui、audit-tools-a、audit-tools-b、audit-docs（2026-11-11 22:3x 派出，都是唯讀、不 commit）。22:5x 用量守門 97%，agent 可能被 hook 叫去提早收尾——收報告時先看 findings.md 有沒有寫完（A～E 五段都在、必讀檔逐行讀完），沒寫完的在用量重置後用 SendMessage 叫回來補或重派。
  - main 自己做完的：靜態分析（工具裝在 scratchpad `main/pytools`，輸出 `main/pyflakes.txt`、`vulture60.txt`、`bandit.txt`）——pyflakes 6 項（未使用匯入 3、沒有佔位符的 f-string 2、未使用區域變數 1）；vulture：`hooks/usage_guard.py:579` 未使用變數 `poll`、`tools/project-scan.py:127` 未使用函式 `count_lines`、`tests/test_installer.py:389` 未使用 `ENV_KEYS`、`tests/test_tools.py:603` 未使用 `quiet`；bandit：沒有 `shell=True`，中風險 5 項都是 `urlopen` 沒限制 scheme（usage_guard.py:130、appdir.py:81、gui_model.py:899、video.py:659／697），高 2 項是 video.py:194／202 用 sha1 當快取鍵（非安全用途）。
  - main 讀碼發現、還沒實跑確認的：(1) `commands.py` `_prune_backups` 只留最近 10 份後，`uninstall --restore-backup` 用 `backups` 第一筆當「安裝前備份」——超過 10 次 update 後第一筆已不是安裝前那份，還原會把本工具的 hook 條目（指向已刪的腳本）寫回 settings.json；(2) `web_config` 每次都備份但不修剪，備份無上限；(3) `release.yml` 只在推 tag 時跑測試，平常 push master 沒有 CI；(4) `project-scan.py` 在這個 repo 找不到入口（`install.py` 等有 `__main__`）。
  - 覆蓋率量測：背景指令在等記憶體閘門（22:4x 可用 1.6 GB < 3 GB，VSCode 佔 6.9 GB）；沒跑成會登記延後清單，之後 `py -3 tools/resgate.py next`。設定檔 scratchpad `main/coveragerc`、`main/covsite/sitecustomize.py`。
  - 注意：基準那次全套測試 main 是直接跑、沒過記憶體閘門（違反規則，之後都用 `resgate.py run`）。
- 第二階段 問題修復與架構改善：**完成（2026-11-12 02:0x 派出、18:3x 做完；含獨立審查的 7 條與 CI 發現的 4 條）**
  - 基準 commit `4ed2108`（master，本機、還沒 push）：VERSION 0.27.0、`tests/test_cli.py`、CHANGELOG 開頭。
  - 5 個修正 agent（opus／high）各在 main 用 `git worktree add` 建的 worktree 裡改、commit 到自己的分支、不 push：`.claude/worktrees/fix-installer`→`audit/fix-installer`（commands、web、fsio、paths、claudemd、manifest、checks、install.py）；`fix-gui`→`audit/fix-gui`（gui.py、gui_model.py、appdir.py）；`fix-hook`→`audit/fix-hook`（hooks/usage_guard.py）；`fix-tools-a`→`audit/fix-tools-a`（resgate、procs、cleanup、video）；`fix-tools-b`→`audit/fix-tools-b`（project-scan、depgraph、moduleInventory、agent-audit、progress-diff＋兩個 skill 的閘門寫法）。每份派工的逐條做法寫在派工說明裡（對應六份 findings 檔的編號）。
  - **2026-11-12 06:1x 現況**：02:1x 五個 agent 才開工就撞 5 小時上限（06:10 重置）。重置後 hook、安裝器用 SendMessage 叫回原 agent（opus）接著做；視窗、工具甲、工具乙改派 sonnet／high 新 agent 接手同一個 worktree（規格從舊 agent 的紀錄取出存成 scratchpad `main/spec-fix-{gui,tools-a,tools-b}.md`；理由：規格已逐條寫死、兩度把 5 小時額度用盡）。7 天用量 06:12 是 56%。
  - main 已做完並提交（本機）：`ff2c45f` CI（tests.yml 新增、release.yml 升 action 大版＋tag 對 VERSION 檢查）。正在做：文件不一致（README 已改、docs／rules 進行中，改前版本備份在 scratchpad `main/docs-before/` 供 progress-diff 比對）。
  - **06:4x**：`57a218d` 文件與規則對齊＋`tests/test_docs_consistency.py`（16 項，剩 1 項失敗＝install.py docstring 的「九題」，等安裝器分支）；`docs/ARCHITECTURE.md` 初稿已寫（未提交，合併後依實際結果校對：預檢、鎖、`preInstall`、hook 狀態檔原子寫入這幾處是照派工規格先寫的）。等 5 個修正 agent 交回。
  - **12:1x 五條分支全部交回並合併**（各壓成一個 commit）：`5cc922f` 安裝器、`b40f2ad` 視窗、`e86f5ca` hook、`ac8e81b` 工具乙、`5db1dda` 工具甲、`f0c186b` main 的跨模組收尾（hook 改呼叫 project-scan 的計數函式、Monitor 進 matcher、視窗文字與解除安裝失敗提示）。五份交回報告的摘要在 scratchpad `main/fixreport-{installer,gui-toolsb,hook,tools-a}.md`。四分支合併後全套 416 項通過（`main/merged4-tests.txt`）；五分支＋收尾後的全套在跑（`main/merged5-tests.txt`）。19 支原始重現腳本已在合併後的 master 重跑，壞行為都消失（輸出在 `main/rerun/`）。5 個 worktree 已移除，分支 `audit/fix-*` 留到發布後再刪。
  - **獨立審查**：派了 1 個 opus agent（任務代號 review-fixes）唯讀審查 `4ed2108..HEAD` 的程式修改找回歸；交回後逐條處理。
  - **第二階段還沒做的**：審查發現的處理；TA-20（三份設定讀取）決定不合併（hook 的測試靠改模組常數隔離、procs／resgate 讀環境變數，硬合會讓測試隔離失效——記進報告當已知技術債）；文件第三批（docs/video.md、troubleshooting 新增列、規則裡提到 `--check` 當閘門的句子、README 工具列）；依賴閘門測試；用新版 project-scan 重產盤點。
  - **13:3x 狀態（5 小時用量 98%，18:00 重置；7 天 28%）**：獨立審查交回 7 條（RV-01～07，P2×4、P3×3）已全部修掉並提交 `7565b5f`；`fd70069` 架構文件／盤點／閘門測試／故障排除；本機全套 486 項通過（`main/final3-tests.txt`）。CHANGELOG 0.27.0 條目已寫（未提交）。修正後的覆蓋率與靜態分析已跑完，輸出在 `main/cov-report2.txt`、`pyflakes2.txt`、`bandit2.txt`（還沒看）。
  - **CI 試跑（分支 `ci/all-os/audit-0.27.0`，run 43161477608；記錄存在 scratchpad `main/ci/*.log`）抓到的，還沒修**：
    1. 五個平台都失敗 1 項：`test_tools_runtime.VideoPartialFiles.test_download_converts_via_part_file_and_renames`（`['--version', 'audio.part.m4a'] != ['audio.part.m4a']`——CI 沒裝 ffmpeg，測試多錄到一次 `--version` 呼叫；是測試依賴環境，要改測試）。
    2. **Windows py3.10 另外 4 項失敗，都是連結（junction）判定**：`test_tools.Cleanup.test_safe_rmtree_does_not_follow_links_and_cache_plan`、`Cleanup.test_worktrees_merged_rebased_unmerged_dirty_and_junction`、`ProjectScanWorktrees.test_depgraph_collect_skips_links`、`ProjectScanWorktrees.test_worktrees_and_links_not_counted`。推測根因：`project-scan.is_link_dir` 靠 3.12 才有的 `os.path.isjunction`，3.10／3.11 的後備認不出 junction → 清理可能跟著 junction 刪到外面的資料（原本就有的問題，以前 CI 只跑 3.12 沒發現）。修法方向：Windows 用 `os.lstat(p).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT`。**這條要優先修並補測試，修完再推一次試跑分支確認 3.10 全過。**
    3. ubuntu 3 項、macos 5 項失敗（486 項中）：`test_gui_audit.GU01…test_path_with_spaces_is_not_truncated`、`test_gui_model.NewDeviceFlow.test_refresh_path_adds_new_dirs_only`（兩個是 Windows 專屬情境的測試，要加平台條件）；macos 另有 `test_tools.Procs.test_real_snapshot_is_fast`、`test_tools_runtime.SameProjectScope.test_defer_by_name_lists_correct_project`。這兩個平台本來就標未驗證；能簡單修的修，其餘記進 PROJECT-STATUS。
    4. release-exe 的 workflow_dispatch 試跑（run 43161494587，新 action 版本）結果還沒看。
  - **接下來**：修 2 → 修 1、3 → 重推試跑分支看 CI → 提交 CHANGELOG → 寫 `PROJECT-AUDIT-REPORT.md`、`PROJECT-STATUS.md`、`docs/PROJECT-ISSUES.md` → 第五階段（本機 `update --with-web --with-video`、`verify`、push master、tag v0.27.0、等 Release 兩個附件、刪試跑分支與 `audit/fix-*` 分支、CronDelete 兩個排程）。
  - （Agent 工具內建的 worktree 隔離在這台被拒絕：它把 `c:` 與 `C:` 當成路徑不一致；留下的 5 個空 worktree 與分支已確認沒有改動後移除。）
  - agent 交回後 main 要做：逐條分支看 diff → `git merge --squash` 進 master（一個模組一個 commit）→ 全套測試 → 重跑 scratchpad `audit-*/` 的重現腳本確認壞行為消失 → `git worktree remove`＋刪分支。
  - 決策：2026-11-12｜「安裝前備份」用備份紀錄的選用鍵 `preInstall`，**不升 `MANIFEST_SCHEMA`**｜舊版 exe 的 `gui_model.read_state` 直接呼叫 `mf.load`、讀到較新的 schema 會丟 RuntimeError（還沒換新的 exe 會整個讀不了狀態）；選用鍵舊程式忽略即可、被舊程式修剪掉時新程式只會拒絕還原（安全）｜`installer/cds/gui_model.py:541`、`manifest.py:60`。
  - main 自己做（不跟 agent 的檔衝突）：`.github/workflows/`（release.yml 升 action 大版、加 tag 對 VERSION 的檢查；新增平常 push 就跑的 tests.yml）、文件與規則的不一致（findings-docs 的 DC-01～22、IN-14、TA-03 的規則句子）、合併後才能做的跨模組項目（HK-10 Monitor matcher 在 `settings_ops.py`、TB-07 hook 改呼叫 project-scan 的計數函式、TA-20 三份設定讀取要不要合併）、`docs/ARCHITECTURE.md`、`docs/PROJECT-ISSUES.md`、依賴閘門測試。
- 第三階段 完整測試與回歸驗證：**完成**——本機全套 488 項通過；19 支重現腳本重跑；CI 試跑四輪（run 43161477608、43199140723、43199910616、43245527060），第四輪五個環境全過；打包流程試跑 run 43199183411 成功。
- 第四階段 專案整理與文件更新（PROJECT-AUDIT-REPORT.md、PROJECT-STATUS.md、CHANGELOG、README、docs/ARCHITECTURE.md、docs/PROJECT-ISSUES.md）：**完成**（`6abae4e`）；文件改寫用新版 progress-diff 逐檔比對 19 個檔，列出的 34 句都是刻意更正。
- 第五階段 最終驗收與報告交付（升版、update、verify、push、tag、Release）：**完成**——本機 update＋verify 於 2026-11-12 23:3x；推送、tag v0.27.0、Release 附件確認見這節最上面與 git 紀錄。

## 接手狀態（2026-11-11 21:1x）

**已發布**：v0.26.1（0.26.0 之後只多了「延後工作分專案」這個修正）。工作樹乾淨、本機安裝 0.26.1、沒有背景任務。下面「11:3x 寫的」那節列的事都做完了：0.25.1 已發（背景指令等到記憶體放行後自動完成）；待辦 A（CLAUDE.md 瘦身）＝0.26.0；待辦 B（Stock-web 兩個 opus agent）結果寫在 CHANGELOG 0.26.0 與 `rules/agent-dispatch.md`。

**還沒做的**：
- 瘦身後一週內看規則有沒有被略過變多：`py -3 tools/agent-audit.py <專案> --since <日期>` 與 `~/.claude/state/source-guard.log`；有退步就 `git revert` 0.26.0 的 core.md 那個 commit 再發一版。
- 語言提醒改成「每則新的都提醒」後樣本還太少：2026-11-11 晚上 Stock-web 只有 1 個 opus agent（`a233a40e`）實際收到第二次提醒，紀錄是「英、提醒、英、提醒、中」，第二次後改中文；另一個（`a2d280af`）一次提醒後連續 7 則中文。下次 Stock-web 多派幾個 opus agent 後看中途文字英文比例（0.26.0 前是 14／27）。〔原句：語言提醒改成「每則新的都提醒」後還沒有真實樣本（下次 Stock-web 派 opus agent 後看中途文字英文比例，0.26.0 前是 14／27）。〕
- 背景 agent＋與主對話同模型＋主對話沒在等工具時的壓縮判定沒有實跑（CHANGELOG 0.24.0）。
- 【全域系統對照】一天一次只有單元測試；11/12 看 Stock-web 第一則提示是否只出現一次。
- 新裝置端對端確認（本檔〈待辦 2〉，等使用者在另一台測）。
- Stock-web 那場對話要重開才吃得到 0.24.0 的延後載入與 0.26.0 的瘦身（由使用者在那邊決定）。
- Stock-web 2026-11-11 18:02 是接續（resume）同一場對話、不是新開；接續後 context 長到 56 萬 token、406 次請求合計約 1.49 億 token。已建議使用者在 Stock-web 開全新對話。
- 量「新對話第一次請求 context」時要注意：數字會隨第一次請求前連上幾個 MCP 伺服器而差幾千 token（2026-11-11 同一設定量到 45,058／49,618／51,032／54,343），比較前後要先確認兩次的 `mcp_instructions_delta` 伺服器數相同。

**這場對話另外處理掉的（不用再做）**：
- （已於 0.26.1 修好：提醒與 `resgate.py next` 只看這個專案登記的）原紀錄：新發現、沒修（2026-11-11 21:3x）：【延後工作（hook）】把別的專案登記的延後工作也叫這場對話去跑——claude-dev-system 的對話被要求跑 Stock-web 的 #15「11f/11g 腳本 tsc」。延後清單是全專案共用一份，hook 提醒時應只提這個專案（登記時的專案路徑與目前 cwd 的專案根相同）的項目，別的專案只提一句「另有 N 項屬於其他專案」。main 沒有代跑，留給 Stock-web 那場對話。

**驗證方式**：`py -3 tools/resgate.py run --desc "全套測試" -- py -3 -m unittest discover -s tests`（輸出導檔、exit code 存變數，不接管線；2026-11-11 為 187 項通過、1 項略過）、`py -3 installer/install.py verify`、`gh release view v<版本>` 確認 exe 與 .sha256。

決策：2026-11-11｜core.md 縮短的條文原文整條搬到 core-detail.md，不逐句改寫分散到各細則檔｜逐句比對工具能直接證明沒有遺漏；分散改寫容易兩邊各留一份不同版本｜progress-diff 舊版 103 句、找不到 0。
決策：2026-11-11｜免金鑰與金鑰版 MCP 說明重複（約 8 KB）維持現況；tavily 金鑰不重新產生｜使用者原話「1.維持現況」「3.不換」｜本檔 v0.24.0 節。

## 11:3x 寫的接手狀態（以下各項已於 0.25.1／0.26.0 完成，原文保留）

**為什麼換對話**：這場對話從早上做到 0.25.1，內容非常長，每回一次都要重讀全部；5 小時用量 11:3x 到 98%（門檻 95%）。使用者說過有重置券不用擔心額度，但繼續在這場做瘦身會很貴又可能被切斷。

**進行中、會自己完成的**：背景指令（這場對話的工作階段）在等記憶體閘門，最多 5 輪、每輪 10 分鐘：放行→全套測試→通過才 update、verify、push、打 tag v0.25.1、等 Release。11:3x 可用記憶體 2.1 GB（門檻 3 GB），佔用的是 Stock-web 兩個 opus agent 的回測。
- 接手先查：`git tag -l v0.25.1`、`git status -sb`、`gh release view v0.25.1`。
- **沒發成功時**（本機 master 比 origin 多 commit、沒有 tag）：`py -3 tools/resgate.py run --project claude-dev-system --desc "0.25.1 全套測試" -- py -3 -m unittest discover -s tests`（輸出導檔、exit code 存變數，不接管線），exit 0 才 `install.py update --with-web --with-video`、`verify`、`git push`、`git tag v0.25.1 && git push origin v0.25.1`、`gh release view v0.25.1` 確認兩個附件。0.25.1 只改 `tools/agent-audit.py` 與它的測試（7 項已單獨通過）。
- 延後清單可能留著幾筆「0.25.1 全套測試」：跑完後 `py -3 tools/resgate.py list`、`done <編號>` 清掉。

**使用者 2026-11-11 的三個決定**（原話：「1.維持現況 2.照你安排做 3.不換」）：
1. 免金鑰版與金鑰版的 MCP 說明重複（約 8 KB）：**維持現況**，不動。
2. 全域 CLAUDE.md 瘦身：**照 main 安排做**——見下方待辦 A，還沒開工。
3. tavily 金鑰（出現在那場對話的工具輸出）：**不換**。

### 待辦 A：全域 CLAUDE.md（rules/core.md）瘦身（使用者已同意，未開工）

- 現況（2026-11-11 量）：`rules/core.md` 27 行、14,327 位元組；合併進 `~/.claude/CLAUDE.md` 後約 6,602 字，每個專案每次請求都帶著。最長的幾條：「上網查資料」「背景任務巡檢」「影片」「教使用者操作任何網站或軟體前」「先找現成做法」「隨時可接手」「專案自動化」。
- 目標：長條文只留「什麼情況觸發＋必做的那一步＋細節看哪個檔哪一節」，細節搬到 `rules/` 細則檔（web-quick.md、web-sources.md、workflow.md、agent-dispatch.md 多半已有對應段落，先確認細則檔已含同樣內容再刪 core.md 的重複，不要兩邊各留一份不同版本）。
- **不可搬走的**（自己定的原則，依據是 2026-11-11 的實測「只在細則檔、沒寫在眼前的規則常被略過」：上網前先讀 web-quick.md，9 個上網的 agent 只有 2 個讀）：每一條的觸發條件與硬性動作要留在 core.md；使用者原話與日期只能移位置不能刪（repo 規則）；hook 會點名的標籤（【改到安裝副本】【背景任務巡檢】等）在 core.md 要找得到對應條文。
- 做法：一次只改 2～3 條；每次改完用 `python ~/.claude/claude-dev-system/tools/progress-diff.py` 逐句比對，確認被移走的句子在細則檔找得到；skill `cds-doc-governance` 有流程。全部改完跑全套測試（有測試檢查 core.md 的內容與長度，改之前先 `grep -rn "core.md" tests/` 看有哪些）。
- 驗收：core.md 位元組數與字數的改前改後；progress-diff 的輸出證明沒有句子遺失；全套測試通過；update 後 `~/.claude/CLAUDE.md` 的區塊確實變短；開一場新對話（或 `claude -p`）量第一次請求的 context 改前改後（量法見 CHANGELOG 0.24.0：讀該對話紀錄第一則助理訊息的 usage）。
- 風險與回復：瘦身後規則被略過變多。上線後用 `tools/agent-audit.py` 與 `~/.claude/state/source-guard.log` 看一週；有退步就 `git revert` 那個 commit 再發一版。
- 版本：次版號（改規則）。同一天不要再連發多版（【全域系統對照】已改成一天一次，但仍盡量併版）。

### 待辦 B：Stock-web 兩個 opus agent 的結果（等它們交報告）

- 2026-11-11 10:35 派的 `a51c3d97`（A2 除權息停損研究續做）、`a96d7f54`（急跌跌深放寬持股上限研究），11:3x 仍在跑。到 11:1x 為止兩個都上網查了資料但沒有先讀 web-quick.md，也還沒讀記憶內文；照設計交報告時會被守門退回一次。
- 看法：`py -3 tools/agent-audit.py C:\Users\88691\Documents\Claude\Stock-web --since 2026-11-11 --detail`（0.25.1 裝好後「重型工作」才不會把讀檔算進去）。要回報使用者：有沒有被退回、退回後有沒有真的補讀（看退回之後的工具呼叫，不是只看報告怎麼寫）、opus 是不是只靠守門兜底。
- 這是第一份 opus 長時間研究型＋守門的樣本；結果寫回本檔與 `rules/agent-dispatch.md`〈agent 開工時實際拿到什麼〉的實測段。

### 其他還沒做的（都記過，列在一起方便接手）

- 背景 agent＋與主對話同模型＋主對話沒在等工具時的壓縮判定沒有實跑（CHANGELOG 0.24.0）。
- 【全域系統對照】一天一次只有單元測試，隔天看 Stock-web 第一則提示有沒有只出現一次。
- 新裝置端對端確認（本檔〈待辦 2〉，等使用者在另一台測）。
- Stock-web 那場對話已壓縮 9 次以上，要重開才吃得到 0.24.0 省下的固定開銷（由使用者在那邊決定）。

## 2026-11-11：v0.25.0（兩個提示的雜訊）

- 使用者原話：「照你建議做」（main 建議的兩項：【全域系統對照】太頻繁、【背景任務巡檢】重複提醒）。做法與數字在 CHANGELOG 0.25.0。
- 驗證：全套 unittest 185 項通過（1 項略過，經 `resgate.py run` 放行）；update 後 settings.json 的 PostToolUse matcher 已含 `CronCreate|CronDelete`；這場對話實跑——建巡檢排程後派背景指令沒有提醒，刪掉排程後再派有提醒。【全域系統對照】一天一次只有單元測試（要隔天才看得到實際行為）。
- 待觀察：Stock-web 10:35 派的 3 個 agent（opus 研究型 2、sonnet 1）交報告後的遵守情況，用 `py -3 tools/agent-audit.py <Stock-web 路徑> --since 2026-11-11 --detail` 看；結果寫在本節下一行。

## 2026-11-11：v0.24.0（修完剩下兩項＋觀察 Stock-web）

- 使用者原話：「繼續全部修好，然後Stock-web也有持續在動作，你可以關注看看改的全域優化系統對它的影響如何」。
- 做了（數字與來源在 CHANGELOG 0.24.0）：①建議守門排除敘述句 ②agent 壓縮判定補完同模型情況（實跑通過）③**新發現並修掉**：firecrawl 兩份工具定義 45 KB 每次請求都帶著，註冊改成延後載入，新對話第一次請求 68,636 → 54,317 token。
- Stock-web 觀察結論：agent 遵守情況好（3 個，見 0.23.0）；主對話沒有被 Stop 守門退回；最大的問題是壓縮太頻繁（2 小時 16 分 7 次），主因是 09:19 換成視窗較小的模型＋固定開銷約 10 萬 token。這次只處理了我們自己造成的那一塊（firecrawl）。
- 還能再省、沒做（都要動使用者的內容或有取捨，先記著）：
  - Stock-web 對話重開才吃得到延後載入；那場已壓縮 7 次，hook 也已建議開新對話。
  - 固定開銷其他大項（字元數，Stock-web 對話實測）：內建工具定義 79 KB、claude.ai 的 artifacts 連接器 29 KB（不是我們裝的）、MCP 伺服器說明 22 KB（其中 `-key` 版與免金鑰版說明重複，約 8 KB）、Stock-web 專案 CLAUDE.md 9,728 字、全域 CLAUDE.md 6,602 字、MEMORY.md 3,614 字。
  - 【全域系統對照】當天對 Stock-web 注入 4 次（這個 repo 一天升了 4 個次版號）。之後同一天的多個小改動盡量併成一版，或把只修 bug 的改成修訂號。
- 沒實跑：背景 agent＋與主對話同模型＋主對話沒在等工具時的壓縮判定（靠 context 大小比較）。
- 這場對話用過的實驗資料夾在 scratchpad 的 `compact-exp/`、`fallback-exp/`（暫存，對話結束可清）。診斷開關 `~/.claude/state/hook-debug.on` 已刪。
- **金鑰外洩到對話紀錄**：main 為了看 MCP 設定印出 `~/.claude.json` 的伺服器網址，tavily-key 的網址帶著 API 金鑰，出現在這場對話的工具輸出（沒有進任何檔案或 commit）。已告知使用者，要不要重新產生由使用者決定。之後讀 MCP 設定只印名稱與指定欄位，不印 url。

## 2026-11-11：v0.23.0（使用者：「都做，我有重置卷所以不用擔心額度」）

- 起因：使用者問「還有甚麼要做或優化的嗎?」，main 列 9 項；第 9 項（新裝置端對端確認）等使用者在另一台測，其餘 8 項的做法、數字、來源在 CHANGELOG 0.23.0。
- 做完並驗證過：①`resgate.py run` ②查證守門分清觸發來源 ③`tools/agent-audit.py`（更正 0.21.0 的 0／81→1／81）④Stock-web 第一批 3 個 agent 的數據，順帶修守門誤擋與漏洞 ⑤SubagentStop 後備在無頭模式實跑通過 ⑥Stock-web 專案版 skill 已對齊、沒改 ⑦agent 中途文字語言提醒，實測有效。
- ⑧agent 自己壓縮被注入主對話開工清單：**已重現**（探針 agent 用 `autoCompactWindow: 100000` 讀大檔；壓縮 2～3 次都被注入、主對話壓縮計數被加）。第一版修法（看 compact_boundary 有沒有落檔）實測無效——hook 執行當下 boundary 還沒寫進檔（非同步；診斷紀錄 mtime_age 14 秒、boundaries 空）。第二版：payload 的 `model`≠主對話模型且＝正在跑的 agent 的模型→agent；模型相同才等最多 2 秒看 boundary 落在哪。**第二版的實跑結果寫在本節最後一行；「模型相同」那條路只有單元測試。**
- 診斷開關：`~/.claude/state/hook-debug.on` 存在時，SessionStart 的 payload 與檔案狀態寫到 `hook-debug.jsonl`；平常不存在。實驗結束已刪。
- 重現方法（之後要再驗）：在一個暫存資料夾放 `.claude/agents/compact-probe.md`（tools: Read、model: haiku、autoCompactWindow: 100000）與一個約 29 萬位元組的大檔，`claude -p "Use the Agent tool … subagent_type compact-probe … 分 9 次各讀 500 行" --model sonnet --permission-mode default --allowedTools Agent Read --output-format json`，再看 `~/.claude/projects/<該資料夾>/<session>/subagents/*.jsonl` 裡 `compact_boundary` 次數與 `hook_additional_context`（hookEvent SessionStart）次數。
- 用量：做到一半 5 小時用量 97%（門檻 95%）。使用者已說有重置券不用擔心額度，所以沒停工，但之後沒有再派新的工作 agent。
- 沒做：第 9 項新裝置端對端確認；「模型相同」時的壓縮判定沒有實跑；opus 長時間研究型 agent 的樣本仍只有 1 個。
- 新發現、沒修：建議守門把敘述句裡的「建議你」也當成提出建議（2026-11-11 main 的收尾回覆寫「會誤建議你開新對話」被退回一次）；`SG_RECO` 要排除「誤建議／會建議／不建議」這類前綴或改成只認句首。
- 第二版實跑結果（2026-11-11，主對話 sonnet、探針 haiku）：agent 壓縮 2 次、注入 0 次、主對話壓縮計數沒有被加；hook 診斷紀錄兩次都是 from_subagent=True、判定 0.0 秒。全套 unittest 177 項通過（1 項略過），用 `resgate.py run` 經閘門放行（可用 4.0 GB）。

## 2026-11-11：v0.22.0（0.21.0 留下的四項全做完）

- 使用者原話：「還沒解決的繼續全都做完。」「你的任務本身也可以派給agent，順便測試效果怎麼樣。如果不衝突的話，能並行處理就並行處理加快速度。」中途問：「然後你現在優化完了嗎?我可以叫Stock-web派agent了嗎?」
- 做了（細節、數字、來源在 CHANGELOG 0.22.0）：①交報告守門（PreToolUse SubagentHandback）＋SubagentStop 後備 ②設定視窗兩個開關、核心區六列自動換行 ③實派 3 個 sonnet agent 做實際工作＋1 個故意違規探針，量遵守率 ④【共用工作目錄】誤報、專案自動化把子資料夾當新專案兩個 hook bug ⑤README 版本需求小節 ⑥Stock-web 的記憶 `do-it-yourself-no-agents` 沒有動：使用者 11/11 已在 Stock-web 對話親自解除（「可以派agent了」），那場對話自己更新了記憶。
- 決策：2026-11-11｜守門攔在 SubagentHandback 不攔 SubagentStop｜SubagentStop 時報告已送達、還會被內部分支觸發｜官方 hooks 文件〈SubagentStop input〉、anthropics/claude-code#87065、#91910。
- 決策：2026-11-11｜`compat.json` 最低版本不抬到 2.1.271｜低於該版只會漏擋不會壞，抬高等於不支援舊版｜README 新小節。
- 決策：2026-11-11｜派工單叫 commit 沒寫分支→照做並在報告揭露（不是拒絕 commit）｜agent 無從判斷哪個分支才對，揭露後由 main 核對；實派的 agent 也是這樣做｜CHANGELOG 0.22.0。
- 沒做／待觀察：
  - SubagentStop 後備只有單元測試，沒有在非 auto mode 實跑。
  - 遵守率樣本只有 3 個 sonnet agent；opus、長時間研究型（Stock-web 那種回測研究）還沒有數據。Stock-web 恢復派工後，用 `~/.claude/state/source-guard.log` 的 `block-agent` 筆數與 agent 紀錄看實際表現。
  - agent 的中途文字仍有一半是英文（最終報告都是中文）；守門只查最終報告。
  - anthropics/claude-code#91910：subagent 自己壓縮時 SessionStart(compact) 不帶 agent 欄位，「壓縮後重新開工」清單可能注入到 agent；payload 分不出來，沒處理。
  - 設定視窗在 980 寬時「用量守門」「查證守門」兩個長勾選框是單一元件，沒有超出但也不會換行。
- 結果：全套 unittest 158 項通過（1 項發版衛生在打 tag 前略過）；update 後 verify 全部通過；v0.22.0 Release 的 exe 與 .sha256 都在。**閘門失誤**：main 的指令寫成 `resgate.py wait … | tail -3 && unittest`，管線把 resgate 的 exit 1 蓋成 0，所以記憶體不足（1.9 GB < 3 GB）時全套測試還是跑了（22 秒，沒有出問題）。之後閘門指令不可接管線，用 `resgate.py wait … && <工作>` 或先單獨跑閘門看 exit code。
- 驗證方式：`py -3 -m unittest discover -s tests`、`py -3 installer/install.py verify`；派一個要它交英文報告的 agent，應被【報告守門（hook）】退回一次。

## 2026-11-11：v0.21.0（agent 不守規則的查證與保底）

- 使用者原話：「它派出去的agent常常都不會遵守該專案裡的規則與長期記憶等等，還有連全域優化系統的規則它也不不遵守，不知道是不遵守還是不會看，你幫我確認看看。」
- 結論：兩者都有。agent 看得到 CLAUDE.md 與 MEMORY.md 索引，但拿不到回覆語言設定、記憶內文、UserPromptSubmit／Stop 守門，工作目錄繼承主對話當下位置；寫進派工單的規則幾乎都照做，只在 CLAUDE.md 的常被略過。數字與來源在 CHANGELOG 0.21.0、`rules/agent-dispatch.md`〈agent 開工時實際拿到什麼〉。
- 做了：SubagentStart hook 自動補語言、工作目錄與分支、記憶路徑、自我核對清單（`subagentBrief.enabled`，預設開）；派工固定條款第 4 條；core.md、skill 同步。
- 驗證：unittest 145 項通過（1 項略過）；update 後 verify 全部通過；實派一個 general-purpose agent（不准用工具）逐字抄出【派工補充（hook）】全文，工作目錄與分支正確。
- 沒做／待觀察：①SubagentStop 守門沒加（沒有量到可用程式判定的違規樣式）；②保底清單送到了，但 agent 會不會照做還沒有實際工作的數據——下次任何專案派 agent 後，看它有沒有讀記憶內文、上網前有沒有讀 web-quick.md；③Stock-web 的記憶 `do-it-yourself-no-agents`（11/10 使用者要 main 全部自己做）仍有效，要不要恢復派工由使用者在那邊決定；④設定視窗沒有 `subagentBrief` 開關，要關只能改設定檔。

## 2026-11-11：複查 0.17.0～0.19.0（Stock-web 對話 11/9～11/10 改的）

- 0.17.0～0.19.0 都已在 master、本機安裝副本與 repo 內容一致（只差使用者自訂的 config/dispatch-config.json，update 保留，屬正常）；unittest 139 項通過（1 項略過）。細節與使用者原話在 CHANGELOG。
- 缺口：0.19.0（`1caafcc`）已推 master 但沒打 tag、沒出 Release，其他裝置拿不到。11/11 補打 `v0.19.0` 並推送。
- 這台 dispatch-config.json 是 11/1 的舊自訂版（fiveHour 95／sevenDay 99），沒有 0.12.0 起的健康檢查與 alignOnUpdate 鍵，hook 用內建預設（與出廠值相同）。使用者說「好，補到設定視窗」→ v0.20.0：視窗可改這些健康檢查門檻與開關（不改的話不寫入），並修正存「專案自動化」會刪掉其他鍵；Release 兩個附件已確認。

## 2026-11-09：v0.16.2（查證守門收緊）

- 使用者同意（「改」）：0.16.0 G 項只要有任一 .md／.json 檔名就算有來源，順口提 PROGRESS.md 就能放行憑印象的數字。改成工作文件與設定檔（`SG_LOCAL_GENERIC`）不算，回測報告等本機路徑照舊放行。舊程式／新程式對照與測試見 CHANGELOG 0.16.2。

## 2026-11-09：v0.16.1（Stock-web 對話派工，A～I 全做，E 照使用者決定；v0.16.0 tag 的 CI 測試因 8.3 短檔名失敗沒出 Release，0.16.1 修好重發）

- 做了：project-scan 不再把 worktree／.next／junction 算進依賴圖、讀 tsconfig 別名、每檔只讀一次（Stock-web 9.2 秒→1.8 秒）；健康檢查比對實際行數；新工具 procs.py（殘留程序）、resgate.py（記憶體閘門＋延後清單，門檻 resourceGate 3 GB、視窗可改）、cleanup.py（安全清理，預設只列清單）；查證守門認本機路徑；git 推送前同步規則與對照提醒點名寫死 `git pull --rebase`；對話暫存每 7 天提醒；派工固定三條款。細節、原話、數字在 CHANGELOG 0.16.0。
- 驗證：`py -3 -m unittest discover -s tests`（137 項，1 項發版衛生在打 tag 前略過）、`install.py update --with-web --with-video`、`verify` 全部通過；hook 量測 PostToolUse +4 ms、UserPromptSubmit +5 ms（中位數）。
- 沒做：E 以外沒有遺留。這台安裝的 dispatch-config.json 是使用者改過的版本（update 保留），沒有新的 resourceGate／procCheck／cleanup 段，工具用內建預設（同出廠值）；視窗改記憶體門檻時會寫入。Stock-web 兩個 skill（progress-handoff、push-gate-deploy）仍寫死 `git pull --rebase`，下次 Stock-web 對話的【全域系統對照】會點名。

## 接手狀態（2026-11-07）

**已發布**：v0.15.1（exe 與 .sha256 都在）。0.15.1＝使用者貼另一台自我測試 9/11：pwsh、docs 改判「有沒有查一手來源」不寫死工具，兩題這台重跑都通過；細節見 CHANGELOG。另一台下次跑全套 11 題確認。工作樹乾淨，沒有未完成的改動或 patch，沒有背景任務。

**2026-11-07 做完**（使用者：「週用量更新了，可以繼續做了…把待辦與問題都修好。」）：
- 原待辦 0、1 全部完成並併成 v0.15.0：一鍵安裝（Python 3.14、Git、Node LTS、Claude Code 官方 stable、Deno）、Deno／Node 分兩列、hook 盤點過期計數改用 project-scan 同一套 .gitignore 判斷、發版衛生測試與 repo CLAUDE.md 規則、併入誤標 0.14.2 的 `95c184c`。原文、查證來源與數字都在 CHANGELOG.md 0.15.0；原待辦內容移到本檔最後「已完成待辦原文」。
- 實測：這台用視窗同一個安裝函式實裝 Deno 2.9.8，PATH 不重開就補回、環境列變 ✅（原待辦 2 第一項完成）。
- 使用者截圖的 AI-Search&Fetch 問題（圖片分析時 Gemini 三個模型 503、轉 41 秒）：在那個專案修好並推送 `97da618`，2026-11-08 使用者允許後已部署（Worker Version aa982a3a，`/api/health` ok），剩手機再傳一次圖片驗證。（原句：正式站還沒部署——`npm run deploy` 被 Claude Code 權限擋下，要使用者自己跑或允許。）細節在 AI-Search&Fetch 的 PROGRESS.md 第十六節。

### 待辦 2：新裝置端對端確認（等使用者下次測；0.15.0 起含一鍵安裝）

- ~~Deno 按鈕裝完環境列是否變 ✅~~：2026-11-07 這台實裝通過。新裝置再看 Python、Git、Node、Claude Code 四個新按鈕（Claude Code 裝完要自己登入）。
- 不經 `/chrome` 勾選後開對話，② 是否自動變 ✅、重開 Chrome 後能否連上（照官方文件寫的，沒實跑）。
- 視窗開著裝 Python 後按「重新整理」是否可用（只做過 PATH 模擬）。
- 先勾「Enabled by default」、之後才裝擴充的流程有沒有正常（使用者 11/4 問過；只驗過設定會保留，官方說偵測不到擴充時會跳安裝提示，都沒實跑）。
- 0.14.2 的 exe 沒有下載來跑過（只跑過原始碼的 --selfcheck）。

### 待辦 3：Stock-web（使用者要自己在那場對話交代）

- 5 個腳本超過 800 行還沒拆（exitStrategy.ts 6,588、register.tsx 866、weeklyGoliveCore.ts 839、histRetest.ts 832、simRulesSnapshot.ts 812），行數閘門只管 src/。拆檔要先估用量給使用者同意。閘門要擴到 scripts/；確定一次性不再修改的才寫進專案 `.claude/dispatch-config.json` 的 `projectAutomation.bigFileExceptions`（逐檔寫原因）。這項不是在這個 repo 做。

### 已知小問題

- 【共用工作目錄】提醒是比對指令文字，指令裡只要出現 `git add -A` 字樣（例如測試資料）也會跳。同一場對話只跳一次，影響小，未修。（2026-11-11 已在 0.22.0 修好：只在 git 真的被當指令執行時才跳，見 CHANGELOG 0.22.0。）

決策：2026-11-04｜YouTube 解挑戰的安裝按鈕裝 Deno 不裝 Node｜使用者說「Node如果比Deno還好就用Node」，查證後 Node 沒有比較好｜yt-dlp wiki/EJS「Deno (recommended) | Enabled by default」、Deno「no file system or network access」、Node 要另外 `--js-runtimes node` 且只有「some permissions restricted」。已裝 Node ≥22 的機器仍算通過。

驗證方式：`py -3 -m unittest discover -s tests`（114 項）、`py -3 installer/install.py verify`。

## 已完成待辦原文（2026-11-04 寫、2026-11-07 完成，只移位置不刪）

**2026-11-04 本輪做完**：0.13.0～0.14.2（細節見 CHANGELOG.md）——全域系統對照 hook、行數上限自動提醒、工具後提醒、新裝置三問題（視窗開著裝的 Python 找不到、Chrome 勾選框被鎖、native host 查成 Desktop 機碼、Deno 按鈕）。

#### 待辦 0：補發 0.14.3（用量重置後第一件，約 5 分鐘）

- 問題：`95c184c`（AI-Search&Fetch 11/4 18:32 提交，project-scan 不算 .gitignore 排除的檔）的版本也標 0.14.2，比 `v0.14.2` tag（`718831a`，18:27）晚 5 分鐘，不在任何 tag 或 Release 裡。VERSION 相同，所以其他裝置「檢查更新」不會判定有新版，拿不到這個修正；CHANGELOG 也有兩段 `## 0.14.2`。這台已安裝的是新的（verify 全部通過）。
- 做法：VERSION 改 0.14.3，把 `95c184c` 那段 CHANGELOG 改標 0.14.3 放最上面，update、verify、push、打 tag、確認 Release 兩個附件都在。不要移動 `v0.14.2` tag。
- 整類修法：repo CLAUDE.md「改這個 repo 時」加一條，多場對話會同時改這個 repo，改動前先 `git pull`、看 `git tag --points-at`／最新 tag；目前 VERSION 已打過 tag 就要往上加，不可沿用；可加測試或 hook 檢查「VERSION 已有 tag 但之後還有非 PROGRESS 的 commit」。
- 同一版一起修：hook 的 `_count_newer`（`hooks/usage_guard.py`，健康檢查「盤點過期」的計數）沒有跟著 `95c184c` 改，仍只排除固定資料夾與點開頭資料夾，被 .gitignore 排除的檔照算。Stock-web 有 436 個被排除的檔（多為 docs/eval 評測輸出），跑評測就可能讓「改過 >20 檔」提早觸發；`--check` 與 hook 算法不一致，違反唯一來源。修法：hook 用同一套 `git ls-files --others --ignored --exclude-standard --directory` 判斷（注意 budget 0.8 秒，git 失敗就照舊），加測試。此項是讀程式碼判定，未實跑重現。
- 已複查沒問題：`fa4bc5c`（0.14.1，Stock-web，逾時自動移背景也提醒巡檢）有 tag 與 Release。這兩個 commit 都是改 repo 再 update，沒有再直接改安裝副本。測試全過、工作樹乾淨。

#### 待辦 1：環境區全部改成一鍵安裝（使用者已提、尚未動工）

- 使用者原話（2026-11-04）：「所有環境安裝的部分可不可以都用成點按鈕就直接安裝，不用再去網頁自己載、自己裝，裝的版本就挑穩定又最新的版本，你覺得如何?」我回答贊成；當時 7 天用量 99%，所以只記錄沒動工。使用者已同意（2026-11-04：「你說的都可以」「可以，都記錄下來到時候接手可以做」），含 Claude Code 用原生安裝不用 winget、Python 選有實測的版本、Deno 與 Node 都裝；用量重置後直接做，不用再問。
- 現況：ffmpeg、PowerShell 7、faster-whisper、Deno 已是按鈕；只有 Python、Claude Code 是「開下載頁」（`installer/cds/gui_model.py` 的 `DOWNLOAD_PAGES`，`installer/gui.py` 環境區）；git 沒有按鈕（`git` 列 action 為 None）。
- 查證過的事實（2026-11-04）：
  - Claude Code：官方 setup 頁寫「WinGet installations do not auto-update」，`Native installations automatically update in the background`；原生安裝 `irm https://claude.ai/install.ps1 | iex`。winget 的 `Anthropic.ClaudeCode` 是 2.1.302，使用者新裝置已是 2.1.318，較舊。→ 建議用原生安裝，不用 winget。
  - git：winget `Git.Git` 2.56.0.4。
  - Python：winget 每個次版本一個 ID（`Python.Python.3.x`）。這次 `winget search` 輸出被 tail 截斷，**最新 ID 沒看到，動工前要重查**；新裝置實測 Python 3.14.10＋faster-whisper 1.2.1 可用，3.14 是有實測的候選。
- 做法：`INSTALL_ACTIONS` 加 python、git；Claude Code 用原生安裝腳本（`INSTALL_ACTIONS` 是 argv 清單，要確認怎麼呼叫 PowerShell）；`installer/gui.py` 按鈕文字表加項；`DOWNLOAD_PAGES` 留作沒有 winget 時的備案。裝完靠 0.14.2 的 `_ensure_python`／`refresh_path` 不用重開視窗。
- Deno 與 Node 兩個都給按鈕（使用者 2026-11-04：「我覺得Deno與Node兩個都裝可以嗎?」，已答不衝突）：Node 用 winget `OpenJS.NodeJS.LTS`（當日 26.13.0），不用 Current 版；環境列要分開顯示兩列或各自有按鈕（現在 `js_runtime` 找到 Deno 就算通過，Node 不會出現按鈕）。`tools/video.py` 的 `ydl_opts` 有 Deno 就用 Deno，不用改。
- 順手修：`tools/video.py` 的 `ydl_opts` 只看有沒有 node，沒查版本；node 低於 22（yt-dlp 最低要求）時仍會指定它，應與 `installer/cds/video.py` 的 `JS_MIN` 同一套門檻（小問題，環境列已會顯示未通過）。
- 裝不了、只能開頁的：Chrome 擴充（商店要使用者按）；登入 Claude 由使用者自己做。
- 驗收：測試涵蓋按鈕動作與沒有 winget 的備案；更新 CHANGELOG、VERSION（次版號），發 Release；最終要在全新裝置實測。


### 2026-11-29 查證問答與固定成本（0.33.0～0.38.0，細節見 CHANGELOG）

- 決策：2026-11-29｜格式類守門（查證／建議／grep）不在 Stop 退回，改成送出前 `answer-check.py` 草稿檢查（一次 Bash）＋來源連結出處檢查｜使用者不要「下面多一段補充」，官方沒有能扣住整則回答的 hook｜code.claude.com/docs/en/hooks（Stop、MessageDisplay）
- 決策：2026-11-29｜一般搜尋 `websearch.py` 起手，內建 WebSearch 只當退路（PreToolUse 擋第一次）｜規則原本互相矛盾｜web-quick.md A 段
- 決策：2026-11-29｜core.md 精簡 5,713→2,767 字（原文 rules/core-archive.md）、skill 說明 1,297→637 字、安裝自動把 12 個 claude.ai 同步 skill 設 name-only｜降低每場固定成本｜實測固定開銷（裝了 vs safe-mode）14,628→7,391 token
- 實測：10 題查證題裝了系統 10/10、沒裝 9/10（q2 Sonnet 快取價四次都照過期資料答錯）；腳本在 scratchpad（fact_eval.py），每題各跑 1 次、樣本小
- 待辦（未做）：用量門檻與題組可再擴大；claude.ai 帳號那邊的連接器要不要關由使用者決定
- 0.39.0（2026-11-29）：設定視窗加「claude.ai 同步 skill」區塊（每個 skill 一個下拉選單）；語言提醒 hook 擴大到主對話；這台 settings.json language 改「繁體中文」。用量守門 91% 收尾，未做：無（功能完成、測試 577 全過）。

### 2026-11-29 待修：舊 exe 自動更新卡在 manifest schema（使用者截圖回報）

- 現象：v0.32.4 exe 按自動更新 → `app/` 已更新為 v0.39.0 → 「套用新版到 Claude Code」時丟 `RuntimeError: manifest schemaVersion 4 比本安裝器支援的 3 新`。
- 根因：`installer/gui.py` `_ask_update.job` 第 2 步 `gm.read_state` 在 exe 內用的是 exe 內建的舊 `manifest.py`（MANIFEST_SCHEMA=3），而 manifest 已被 0.38.0 升到 4；例外直接結束 job，第 3 步（換 exe）沒跑到，所以舊 exe 永遠換不掉自己。
- 已修（0.39.1，Release 附件已確認）：安裝程式碼與 exe 內建不同時改用系統 Python 跑 `app/installer/install.py update`；第 2 步失敗也繼續換 exe。已部署的舊 exe 修不到，需手動換一次（這台 dist/ 已換成 v0.39.1，舊檔備份為 `.v0.32.4.bak`）。
- 已查（2026-11-29）：`test_hooks.AnswerCheck.test_same_rules_as_stop_guard` 偶發失敗的根因是 `answer-check.py main()` 沒給 `--transcript` 時抓目前資料夾最新 .jsonl——就是跑測試那場真實 Claude 對話——與真實 websearch 存檔，`https://x.y` 有沒有出現過隨環境變。測試改成預設 `--no-provenance`、WS_DIR 指到暫存資料夾，另加 `test_main_provenance_uses_given_transcript` 用假紀錄測出處；只改 tests/，不升版。
- 實測（2026-11-29 晚，0.39.1，同一套 10 題、各跑 1 次）：q10 裝了組被 API 安全機制擋下（`safeguards flagged this message`，非系統答錯），排除 q10 後 9 題：裝了 9/9、沒裝 8/9（q2 又答錯）；裝了 token 1,610,356→1,497,481、美元等值 2.47→2.30（比 0.37.0 降約 7%）、總秒 257.8→332.2（多 29%，工具呼叫 33 對 33，語言提醒 0 次觸發，原因未查明、樣本只 1 次）；沒裝 185.3 秒、1.89 美元。結果在本場 scratchpad `facteval-out-0391/summary.json`。

### 2026-11-29 0.39.1 變慢原因與用量／速度優化研究（使用者：「查一下為什麼時間變長了，還有看看用量與速度能不能在更優化，去上網、GITHUB等多項管道都在查」）

- 變慢原因（對話紀錄時間戳拆解）：工具時間 53→60 秒幾乎不變，模型時間 210→308 秒。API 輸出速度兩組都降：裝了 86→70 tok/s、沒裝 80→67 tok/s（19:45 比 14:05 慢約 17%）；裝了組多的約 93 秒中約 56 秒是 API 變慢、約 37 秒是輸出多 18%（18,098→21,328，單次樣本波動）。語言提醒 0 次觸發、過程說明只多 173 字元，不是 0.39 改動造成。
- 費用組成（0.39.1 裝了、9 題）：寫快取 72%、輸出 17%、讀快取 11%（以 1 小時快取 $8/M 估算與實際 $2.305 相符）。
- 送出前檢查：那一步占輸出 35%、模型時間 28%，草稿與最終回答各寫一次；評測 19 次檢查擋下 0 次，實際對話 34 次擋下 4 次（約 12%，漏標〔已查證〕3、漏來源 3、沒看過的網址 1）。
- 開場固定內容：裝了 27.4k、沒裝 21.5k token（系統每場約 +5.9k）。websearch search 結果平均 5,578 字元，是內建 WebSearch（2,636）的 2 倍多。
- 查證過的外部資料：快取 TTL 可用 `CLAUDE_CODE_PROMPT_CACHE_TTL`／`promptCacheTtl` 設 5m 或 1h，訂閱額度內主對話預設 1h（code.claude.com/docs/en/prompt-caching）；官方沒寫訂閱額度如何計 1h 寫入，互動使用常閒置超過 5 分鐘，不改。Fast mode Opus 5.5 最快 2.5 倍、單價 2 倍（anthropic.com/claude/opus）。jserv/cjk-token-reducer 以翻譯壓縮中日韓輸入（會把提問送 Google 翻譯，不採用），其 BPE 數據稱中文 2～3 倍 token（非 Claude 實測）。rtk-ai/rtk、Open330/context-compress 壓縮命令輸出。
- 候選優化（未做，待使用者決定）：①送出前檢查改「只送含數字／建議的句子」或改 Stop 檢查（後者會在下面補段，使用者之前不要）；②思考改英文、回覆維持中文（規則原本要求思考用中文）；③websearch search 預設結果縮短（需重跑評測確認不增加 fetch 次數）；④需要快時用 /fast。
- 0.39.2（2026-11-29，使用者：「有沒有辦法沒代價就優化?」）：做了兩項零代價改動——hook 延後載入 urllib（PostToolUse 181→97 ms）、answer-check `_norm_blob` 不再 re.sub（長對話快 10～30%，並修網址參數夾網址的誤判 6 例）。搜尋去重評估後不做（完全相同只省 0.9%）。送出前檢查「寫兩次」、思考語言、搜尋摘要長度都沒有零代價解法，仍待使用者決定。Release 附件已確認。


### 2026-12-03～08 doctrans 規格書繁中語意整理（0.43.0～0.47.0，細節見 CHANGELOG）

- 起源：KSZ8863 規格書翻譯專案（`0_一般對話/KSZ8863_繁中整理/`，已完成）的流程整合成 `tools/doctrans.py`＋`tools/doctrans_lib/`＋skill `cds-doc-translate`（Gemini 免費方案翻譯、PyMuPDF 抽圖換中文、headless Chrome 印 PDF）。
- 廠牌支援依序加入（使用者原話）：0.44.0「幫我支援 TI、ST 這類其他廠牌的規格書格式。」；0.45.0「也幫我支援 ADI、NXP 的規格書格式」；0.46.0「也幫我支援 Infineon、Renesas 的規格書格式，文件你一樣直接下載就好不用問我」；0.47.0「也幫我支援 onsemi、Microchip 舊 Atmel 的規格書格式」「一樣要下載的你自己用，不用問我」。
- 0.47.0 狀態（2026-12-08 確認）：commit 490df4c、tag v0.47.0 已推、Release 附件 2 個已確認；全套測試通過（skipped=4）；install update＋verify 全部通過。
- 驗證方式：14 份樣本（暫存於對話 scratchpad `vendor_pdfs/`，重開機可能被清）用 `regress.py` 新舊版逐張比對圖範圍／小節／init 設定；KSZ8863 36 張圖範圍歷次不變。端到端只用 Flash-Lite 測格式（沒跑 review），語意品質未評。
- 已知限制（未做）：沒圖說的圖預設不擷取（`fig_uncaptioned` 對所有文件開會把表格、整頁文字也當圖，實測 12 份多出 1～18 張、混雜）→ 目前靠排版時列出「譯文有標記但原書找不到的圖」讓人決定；三張並排或局部雙欄的圖偶爾帶到鄰圖邊緣或另一欄文字（PCA9685 圖 13、ISL29125 圖 11）；Maxim、Nordic、Silicon Labs 等未實測。
- 下一步：無指定待辦；使用者若要再加廠牌，流程同上（下載樣本→init＋figtest 檢查→修→14 份回歸→Flash-Lite 端到端→發版）。

### 2026-12-08 多把金鑰輪替＋Gemini 依當下狀況排序（0.48.0，細節見 CHANGELOG）

- 使用者原話：「我想要把視窗設定的各金鑰可以填不只一個……當有免金鑰可用還是優先使用，再換金鑰版，金鑰版也不能用再看看有沒有其他相同的但不同金鑰可用，直到都沒有才用其他替代金鑰」「gemini都優先使用適合使用且免費版能用的最高等模型，若額度用完不能用就直接換試下一把金鑰，直到每把金鑰的最高等模型都用完再用下一等模型」「要用成會去看當下的實際狀況」。
- 決策：2026-12-08｜MCP 只帶第一把金鑰，多把輪替做在 websearch.py｜每多一個 MCP 伺服器每次請求多讀一份說明｜使用者確認「好，沒問題」
- 決策：2026-12-08｜Gemini 等級＝官方價格頁付費輸出單價（Gemini 4 改元素命名，名稱看不出等級）；免費與否看價格頁 Free Tier；停用頁停用日已過不用｜aistudio.google.com/docs/pricing、/docs/deprecations
- 查到：官方「Rate limits are applied per project, not per API key」——同專案多把金鑰共用額度（已寫進視窗說明、docs、gemini_pool status）。條款頁只抓到前 25,115 字，有沒有禁止多專案規避額度的條文未能確認。
- 狀態：commit c336a11、tag v0.48.0 已推；全套 677 測試通過（skipped=4）；update＋verify 全部通過；真實呼叫 gemini_pool／doctrans ask／video ask 各 1 次成功；視窗實際加一把、刪除驗證過。
- 未做：大改應由另一個 agent 獨立驗證——因用量守門（5 小時 91%）沒派，下次可補；Release v0.48.0 附件 2 個（exe、.sha256）已確認；圖中標籤用 bulk（Flash-Lite 先）是我加的取捨，使用者若要一律最高等可改 doctrans KIND_PROFILE。
- 0.48.1（2026-12-08，使用者：「新增金鑰好像沒辦法田是哪個帳號註冊的」）：帳號備註改成每把金鑰一格，keyNotes 一則存字串、多則存清單；commit 967a910、tag v0.48.1、Release 附件 2 個已確認；全套 678 通過、update＋verify 通過。
- 0.49.0（2026-12-08，使用者：「視窗上下滾動的時候會有點延遲」「整體視窗現在看起來很陽春，字體也很擠」「字體換別的看看，現在感覺太細了不清楚」「讓每個專案或是該本機全域每次使用這些金鑰時，都能照著前面我說的金鑰規則來走」「若要測試的話，最多只能用總用量的20%」——確認指外部金鑰額度）：捲動改累積＋像素捲動；clam 配色、白色區塊、自繪勾選框、字型 Noto Sans TC Medium（這台沒有 Microsoft JhengHei）；core.md 金鑰一條＋web-sources.md 2d；keypool.TestBudget（CDS_KEY_TEST=1）。commit 64583e9、tag v0.49.0；全套 682 通過；update＋verify 通過。未做：其他專案（Stock-web 等）的程式還沒照新規則改成多把金鑰——規則寫了「下次動到那段程式時一併改」；獨立 agent 驗證仍未補。
- v0.49.0 Release 附件 2 個（exe、.sha256）已確認（2026-12-08）。0.47.1（另一場對話的 websearch 限流誤判修正）沒有單獨打 tag，內容已包含在 v0.48.0 起的 Release。
- 入口（下次接手先看）：`tools/keypool.py`（金鑰清單 key_list／load_keys、冷卻 Cooldown、測試額度 TestBudget、`status` 指令）、`tools/gemini_pool.py`（模型排序 Catalog、輪替 Pool、`status／refresh／reset`）；安裝器同規則在 `installer/cds/web.py` key_list／set_key_args／desired_registry；測試 `tests/test_keypool.py`。狀態檔（只在本機、只存金鑰指紋）：`<CLAUDE_HOME>/state/keypool.json`（冷卻）、`keypool-test.json`（測試用量、學到的額度）、`gemini-catalog.json`（價格頁與模型列表快取）。
- 資安檢查（2026-12-08，使用者：「確定repo、Release、exe等都沒有敏感資訊及金鑰」）：以本機 local.json 的 21 把金鑰與 11 個帳號 email 逐值比對（不印出值）——repo 工作目錄、git 全歷史 2,672 個物件與 commit 訊息命中 0；local.json／websearch-servers.json／.env 從未進 git；常見金鑰格式（AIza、tvly-、ctx7sk-、sk-ant-、ghp_ 等）只找到 tests/test_cli.py 的假值 `tvly-SECRET-0123…`；v0.49.0 exe（雜湊與 .sha256 相符）原始內容與解開的 997 個壓縮區塊命中 0；Release 說明只有版本比較連結。
- 已決定（2026-12-08，使用者：「不用清」）：repo 是公開的，最早 3 個 commit（cad6afb、2e43262、f6c7ca0，2026-10-17）的作者 email 是使用者本人信箱，其餘 260 個用 123@gmail.com。不改寫歷史，維持現狀。
- 踩過的坑：Bash heredoc 寫 Python 時 `\` 會被吞一層（`\b` 變退格字元、`\n` 變真的換行）——含反斜線的程式碼改用 Edit 工具寫；截圖設定視窗前要確認 `screen.py focus` 真的切到前面（使用者在用 Chrome 時曾截到瀏覽器畫面、滾輪也捲到瀏覽器），使用者在用電腦時先別操作桌面。
- 0.50.0（2026-12-08，使用者：「把金鑰和操作電腦那兩條縮短，然後你再看看現在的各項功能說明或規則能不能在需要用的的時候再讀，像搜尋工具那樣，不影響功能的同時又能省token」）：core.md 只留觸發句、細節指向 web-quick.md／web-sources.md／core-detail.md／新檔 rules/windows.md；上網查資料只壓縮措辭（每次查證都用，整段搬走反而更耗）。實測全域 CLAUDE.md 3,613→2,603 token。精簡前全文存 core-archive.md，progress-diff 舊 74 句全找得到。commit 2f481a7、tag v0.50.0、Release 附件 2 個已確認；全套 682 通過；update＋verify 通過。前一題的分析（0.32 後哪些會耗 token）：固定成本仍低於 0.32.0；主要動態成本是送出前檢查（是否放寬由使用者決定，未改）。
- 0.51.0（2026-12-08，使用者：「可以把每一版改了甚麼都加在視窗上，用成點開一個按鈕後顯示出來嗎?」→ 更正「不用每一版，用長像你剛剛那樣整理的那種內容就好」「一樣版本、類型、內容就好」）：設定視窗頂端「功能總覽」按鈕，次視窗顯示 `docs/whats-new.md` 的「版本／類型／內容」表（人工白話摘要、相近版本合併，16 列）。之後每次改 VERSION 都要在表最上面加一列並改標題版本（repo CLAUDE.md 已寫、`test_gui_model.WhatsNew` 會擋）。commit 2579f75、tag v0.51.0；全套 686 通過（skipped=4）；update＋verify 通過；視窗實際開啟、點按鈕、捲到底截圖檢查過。Release 附件 2 個（exe、.sha256）已確認（GitHub API；這台 PATH 沒有 gh）。已知取捨：Tk 只在空白斷行，內容欄改用不斷行空白後數字偶爾會從中間斷行（如「3,613」）。
- 0.52.0（2026-12-08，使用者：「上下滾動還是怪怪的，就不能用得像網頁一樣順暢嗎?」）：根因是整頁同一框架、Tk 每捲一次移動全部 396 個元件（37 ms／幀）。改成 SectionStack（卡片畫在畫布上、內容分段，金鑰區每種一段＋align_columns 對齊）＋SmoothScroll（網頁式先快後慢動畫、依時間換算）。實測捲一幀約 17 ms、滾 3 格 17 幀約 300 ms（約 52fps）；剩下的時間是 Tk 重畫看得到的元件，沒辦法再省。Release 附件 2 個已確認（GitHub API）；全套 692 通過；update＋verify 通過；頂端、金鑰區、底部截圖外觀與原本相同。量測腳本在本場 scratchpad（frame_cost.py、frame_pos.py、scale*.py），重開機可能被清。注意：量測要等背景執行緒結束（開窗的狀態偵測會搶 GIL，數字偏高約 20%）。

### 2026-12-09 看圖與處理圖：tools/imgkit.py＋skill cds-image（0.53.0，細節見 CHANGELOG）

- 使用者原話：「我想要把這個專案看懂圖與處理圖片等圖片相關的技能及經驗加到……全域優化系統專案裡……但不是指包含進貨檢驗整理這部分，而是通用的任何圖片都可以」；「skill 名稱用 cds-image」可以；進貨單 SOP「不用動」；「Pillow 等套件併進「開發工具」勾選項」可以；Word、PowerPoint 檢查指令「要」。
- 來源：`Andy/4_進貨單` 照片瑕疵 Quality Report 專案（SOP 在該資料夾 `進貨單品管報告製作SOP.md`），只取通用做法。
- 狀態（2026-12-09）：程式、skill、測試、文件完成；全套 709 通過（skipped=4）；本機 update＋verify 全部通過（pillow 13.0.0、openpyxl 3.1.5、pywin32、skill cds-image）。實測：同一組座標 annotate 與原手寫腳本 14 張逐像素相同；Word／PowerPoint 實建檔測 images 與 render。
- 獨立驗證 agent（sonnet／medium）回報 3 中 5 低問題，main 核對後全部修正（中文字型、xlsx 絕對座標／跨格圖、文字範圍誤判空白、友善錯誤訊息、compress 覆蓋原檔、grid 超出、透明 PNG、stderr 編碼）並各加測試；SKILL.md 補佔位符、輸出位置、置中只有 Excel。修後全套 716 通過（skipped=4）、update＋verify 通過。
- 完成（2026-12-09）：commit 0413de4、tag v0.53.0 已推；Release 附件 2 個（claude-dev-system-settings.exe、.sha256）已確認（GitHub API）。

## v0.54.0：各家模型照事實正確性一起比、專案測試額度本機＋正式站合計（2026-12-09）

- 使用者原話（AI-Search-Fetch 對話）：「各項功能都要用適合的模型，然後優先使用該類型模型的最高等，全部金鑰都沒了再換次等」「測試本機加正式站最多只能占用個模型額度的20%」「不同家的每個模型你也要去看哪個回答品質最好、最精準，全部一起比較。還沒做的也做，全域系統也要補」。
- 內容：`tools/model_quality.py`（LMArena text_factuality）、gemini_pool 照它排＋30 天內停用排最後、keypool 補 groq／serpapi／openrouter 額度與 `spend_fp`／`used_fp`／`blocked_all`、規則 2d／2a。
- 驗證：同一份假資料 Python 版與 AI-Search-Fetch 的 TypeScript 版逐項相同（交叉驗證）；全套 727 通過；本機 update＋verify 全部通過；實跑 `model_quality.py status` 與 `gemini_pool.py status`，best 順序變成 hydrogen → 3.5 Flash → 3.7 → 3.6 → 3.8。
- 完成（2026-12-09）：commit 07195ae、tag v0.54.0 已推；Release 附件 2 個（claude-dev-system-settings.exe、.sha256）已確認（GitHub API；這台 Bash 沒有 gh 指令）。
- v0.54.1（同日）：使用者「3.5 Flash → 3.7 → 3.6 → 3.8，這樣排怎麼感覺是倒過來的?」→ 文字分數改兩榜平均、Gemma 最後備援、規則 2a 寫明「每把金鑰用完才換次一等」。commit 49d29a2、tag v0.54.1；Release 附件 2 個已確認（GitHub API）。
- v0.54.2（同日）：規則 2d 第 4 條補「送出就算（逾時也算）、換來的 token 算原金鑰」與「額度數字會過期是長期問題（Gemini 只在 AI Studio 帳號頁可看，靠 429 quotaValue 自動校正）」。
- v0.55.0（2026-12-21，AI 課期末報告對話）：使用者「然後你也幫我把原論文下載下來，並用全域優化系統的工具翻譯成中文版，原文與中文都要留。」「做完後可以反覆優化，並把這次經驗也加到全域優化系統，及發布新版本，exe也要。」→ doctrans 支援學術論文（columns.py 雙欄依欄位擷取、doc_type＝paper 論文版提示詞、圖直排軸名與刻度、不切到圖說、首頁標題規則、pdf_meta 關檔）。驗證：全套 739 通過；雙欄規格書回歸（ADXL345 判雙欄但仍走 markitdown、LM317 單欄）；本機 update＋verify 全部通過、用安裝版實跑論文 init 正確；He et al. 2016 成品 15 頁、verify 缺 0、表格儲存格遺失 0、原文 221 種小數全在譯文。commit 3fb2dee、tag v0.55.0；Release 附件 2 個（exe 14,180,169 bytes、.sha256）已用 `gh release view` 確認，tests 與 release-exe 兩個 Actions 都成功。
- v0.55.1（2026-12-21）：使用者「把表格第一欄對齊的問題也修好」→ makepdf `center_columns` 整欄決定對齊，測試 `TableAlign`；全套通過、本機 update＋verify 通過；commit d4fac9a、tag v0.55.1，Release 附件 2 個（exe 14,182,242 bytes、.sha256）已用 `gh release view` 確認，兩個 Actions 都成功。
- v0.55.2（2026-12-21）：功能總覽視窗 150% 縮放截字、cds-doc-translate 拆成 SKILL／papers／datasheets 三檔用到才讀；Release 附件 2 個已確認。
- v0.56.0（2026-12-22）：使用者「太多地方都變了，要改的跟原本近乎一樣」→ `doctrans.py layout` 保留原版面翻譯論文（BabelDOC 0.8.2 獨立環境）。驗證：全套 746 通過、本機 update＋verify 通過、He et al. 2016 實跑 45 秒（12 頁、尺寸同原文、逐字比對無誤刪）；尚未用第二篇論文實測。commit bc20637，Release 附件 2 個已用 `gh release view` 確認。
- v0.58.0（2026-12-22，Stock-web 對話）：使用者「影片工具抓 YouTube，你在試試看，實際查證…總會有辦法解決」→ 實測家用全通；Oracle 東京、Modal 只有搜尋可用，資訊／字幕／下載被 bot check 擋。`transcript` 被擋時改用 Gemini 讀 YouTube 網址、每 30 秒一段（涵蓋 97.6%、正確 97.4%），分段存檔可續跑。Oracle 主機實跑通過；全套 752 項、GitHub tests 通過；exe 與 .sha256 已上 Release；本機 update＋verify 全部通過。**未做**：中文影片準確度、雲端 Claude 環境安裝本系統（`~/.claude` 不會帶到雲端，setup script 要使用者決定）。


## 2026-12-22 v0.59.0：兩道關卡（已發布）
- 使用者要求：「開始，照這樣做到完成並發布，並告訴我會多耗多少token及等待時間。」；中途追加「每次我說的話在給我開始前，都要去看是不是真的都照我的原話做到的了」「不要甚麼都等我問才確認，要自己去確認，有發現不符合我原句的地方就要用到符合為止，不要每次都我問才知道要再檢查，這是要自動自發的」（已進 rules/core.md 與回答檢查 C 條）；「然後你先無視用量守門，撞到上限就設定額度重置後繼續做，直到做完為止」。
- 版號：原訂 0.58.0，另一場對話 01:57 先發了 v0.58.0（影片），所以改發 0.59.0。
- 實測：驗收 8 項各跑多輪全對；這場對話 30 則真實回答重播，「只剩 GPU 和框架不同」5/5、「沒辦法重跑」3/3 抓到；VS Code 獨立視窗實測：被退回那則畫面上沒出現、動手前確認會擋寫檔並由模型逐句對照後放行。每次檢查約 US$0.028、中位數 6.3 秒（九成 10 秒內、最長 13 秒）；以這場對話推算約多主對話 5% 費用（送檢 141／361 則）。
- 實測中改的設計：Haiku 誤擋多（正常進度說明 12 則退 9 則）→ 只用 Sonnet；關掉檢查呼叫的快取（$0.064→$0.035）；工具紀錄 14000 字；全稱句（只剩／都一樣／沒辦法…）由程式點名；hook 提醒列入證據；檢查失效時標「沒有經過檢查」不默默放行。
- 已安裝到這台並 verify 通過；VS Code 設定只加 `claudeCode.claudeProcessWrapper` 一行（新開的對話生效）；tag v0.59.0、Release 附件已確認。
- 已知限制：檢查模型判斷不是每次都一樣（同一則有問題的回答，加點名前 3 次抓到 1～2 次）；退回後的重寫會另外花主對話的額度。

## 2026-12-22 雲端安裝全域系統（討論中，未動手）
- 使用者：「寫好讓雲端自動安裝全域系統的開機腳本，但要設開關，隨時能開啟或關閉整個全域優化系統，也可以各項功能單獨控制…先與我討論，不要動作。」「全域優化系統雲端也要能隨時更新，不管是改優化系統還是更新新版優化系統都要。」
- 已提方案 A～D：A 開機腳本只管第一次安裝（快取約 2 天過期）；B 總開關＋各功能開關接現有開關；C 每場開工比對版本自動 update；D 雲端改系統只推 main，tag 由 GitHub Actions 依 VERSION 自動打再 workflow_dispatch 建 exe（GITHUB_TOKEN 建的 tag 不觸發其他 workflow）。
- 雲端推 tag 實測（使用者「tag沒試過你怎麼知道不行，不要擅自下定論。」；雲端 session「Stock-web 環境檢查」在 Stock-web 實跑）：git push 輕量 tag、git push 附註 tag 都 HTTP 403；`gh api POST git/refs` 回 403「Write access to this GitHub API path is not permitted through this proxy」。GitHub 上沒有留下 cloudtest tag（本機 ls-remote 確認）。→ D 照 Actions 自動打 tag 做。
- 〔已完成 12/22：使用者確認後實作，0.62.0～0.62.2，Linux（Micro、雲端）實跑通過，見下面 0.62.x 條〕原「待使用者確認 A～D 後實作；安裝器還沒在 Linux 實跑。」
- 2026-12-22 01:15～01:25 UTC Micro 試裝（使用者「照這個方案先在 Micro 試裝開機腳本，試完記得要刪掉並清除乾淨，最後也確認A1腳本有沒有繼續在跑」）：草稿在分支 `cloud-setup-draft` 的 `installer/cloud/cds-cloud-setup.sh`（install／start／apply 三個子命令、CDS_* 環境變數開關）。假家目錄 /tmp/cdstest、非 root。
  - 安裝 146 秒成功；Ubuntu 24.04 pip 被 PEP 668 擋 → 腳本設 `PIP_BREAK_SYSTEM_PACKAGES=1` 後通過；verify 只剩 ffmpeg（要 apt、需 root，腳本已加 root 時 apt 裝，Micro 沒試）。
  - 開關：9 個單項全關、全開都照預期；`--usage-guard off` 會把整支 hook（8 個事件）拿掉，所以開關改名 CDS_HOOKS＝全部 hook 功能。總開關關＝uninstall（CLAUDE.md 區塊、13 個 skill 都移除），開回 41 秒裝回。
  - 開工自動更新：裝真正的 v0.58.0 → start 23 秒升到 0.59.1（直接改 VERSION 檔模擬無效，安裝器保留使用者改過的檔）。
  - 清理：rm -rf /tmp/cdstest 與試裝期間產生的 /tmp/.ses（01:17:51 建，落在 verify 期間）；家目錄只有 retry.log 有變；a1-retry active、01:25 第 21,153 次仍容量不足。
  - 還沒測：雲端（root、git、私人 secrets 的 local.json 金鑰、ffmpeg）；Claude Code 是在 SessionStart hook 之前還是之後讀 CLAUDE.md／skills（決定開關要不要開新對話才生效）；改 dispatch-config.json 旗標會讓 update 不覆蓋該檔（之後改成環境變數覆寫）。
- 2026-12-22 v0.60.0（使用者「用量守門開關的範圍比預期大，這可以分開吧，你沒實際嘗試改正怎麼知道」）：用量門檻提醒拆成單項開關——`web --usage-alert on|off`（local.json usageAlert）、環境變數 `CDS_USAGE_ALERT=0`（優先）、設定視窗勾選；只停【用量守門（自動）】，其他 hook 功能照常。全套 782 通過；本機實測關／開後 hook 都是 8 個、verify 全過；Release exe＋sha256 已確認。開機腳本草稿（分支 cloud-setup-draft）已改用 CDS_USAGE_ALERT。
- 2026-12-22 雲端實測第一階段（雲端 session「Stock-web 環境檢查」，root、Ubuntu 24.04.5、Python 3.13、git／ffmpeg／node 都有）：安裝 18.9 秒 verify 0 個 ❌；9 個開關全關全開照預期；usage-alert 單項關後 hook 仍 8；總開關移除與 13 秒裝回；v0.58.0→0.60.0 自動更新 12.4 秒；codeload 被雲端代理 403（腳本有 git 走 git clone 不受影響）。發現兩問題已修：①改 dispatch-config.json 旗標使 uninstall 留檔、重裝不接管 → 0.61.0 改由 hook 讀 CDS_TASKCHECK／CDS_SUBAGENT_BRIEF／CDS_PROCCHECK／CDS_PROJECT_AUTO 環境變數（全套 785 通過、Release 附件已確認、本機 update＋verify 通過）；②start 未安裝時多跑一次 update → 草稿改成已安裝才比版本。未測：讀私人 secrets repo（那個 session 只開放 Stock-web）。已請雲端重測修正版。
- 2026-12-22 雲端重測 0.61.0 修正版：4 步全過（未安裝直接 start 17 秒只裝一次、總開關關開不再出現「已存在且不是本工具寫的」、hook 直接讀 CDS_* 環境變數全對、清理乾淨）。草稿再補：安裝後從 GitHub 下載自己到 ~/.claude/cds-cloud-setup.sh 並在 settings.json 加 SessionStart（startup）hook 跑 start；start 時若掛 secrets repo 就合併 local.json 的 keys／keyMode。本機暫存實測：hook 只註冊一次、保留原有 hook、合併 12 種金鑰且保留其他偏好、不印值（4920e7a）。下一步：第二階段由使用者把 bootstrap 貼進雲端環境 Setup script、開新對話驗證規則／skill／hook 是否載入。
- 2026-12-22 v0.61.1（使用者「修盤點誤報」，雲端 Stock-web 對話）：健康檢查「盤點之後改過幾個檔」改用 project-scan 的 `diff_index` 比內容，不再只看修改時間（雲端重新 clone 誤報 4,958 個、實際 21 個）。全套 786 項通過（Linux，Windows 專用的略過）。在分支 `claude/blissful-brown-b0q4vx`，**還沒併 main、沒打 tag、沒發 Release**（雲端推 tag 會 403，要在電腦做）。
- 2026-12-22 0.62.0～0.62.2 雲端全域系統完成（使用者「好，剩下三件和併主線都做完」）：開機腳本併進 main（installer/cloud/cds-cloud-setup.sh、docs/cloud.md）；Default 環境 Setup script 改從 main 下載、存放庫加 secrets（Chrome 實際改並重開確認）；py 轉接；照抄電腦 dispatch-config（secrets/claude-dev-system/dispatch-config.json，90／97）；自動打 tag（auto-tag.yml，0.62.0～0.62.2 三次都由它打 tag 並建好 exe）；雲端用量：沒有憑證檔、沒有 OAuth 變數、網頁版不執行狀態列（statusline-seen.json 多輪回應後仍不存在）→ 記為限制，不把帳號 token 放雲端。雲端第三輪：自動更新 0.62.1→0.62.2、Claude 掛上 secrets 後金鑰 12 種、門檻 90／97（該輪訊息有提示照 hook 掛 secrets，未單獨驗證不提示時是否會掛）。secrets 加 CLAUDE.md 防專案自動化誤建檔；〔已完成：使用者「好，雲端對話和不會用到的分支都刪掉」→ 刪了 secrets 分支 claude/gallant-cori-zyc3ot、本 repo 的 cloud-setup-draft（內容已在 main 的改良版）與 claude/blissful-brown-b0q4vx（已併入），以及 5 個已完成的雲端對話；兩個 repo 現在只剩 main〕
- 2026-12-22 0.63.0（使用者「你現在還是一直重複說話…要不要改善？」「好，但最好還是直接有扣住」）：舊對話 claude.exe 由 Code.exe 直接啟動、帶 --include-partial-messages（實查兩個 12/21 開的 VS Code 對話都是），回答檢查扣不住；gate.py 每場查一次 CLAUDE_PID 參數，扣不住時退回只要求「更正：」不整則重寫。全套測試通過、Release 附件已確認、本機 update＋verify 通過。待確認：使用者開新 VS Code 對話後，該對話的 claude.exe 上層是 cds-claude.exe、不帶 --include-partial-messages（目前沒有新對話可比對）。
- 2026-12-22 扣住實測（使用者「我現在沒辦法開新對話，有辦法改用雲端測試嗎?」並核准暫改雲端安裝副本）：①本機直接執行 cds-claude.exe（假程式印參數）：--include-partial-messages 被拿掉、其他參數含空白完整；VS Code 設定指向它。②雲端新對話：claude 未帶 --include-partial-messages，_streams_live()=False。③雲端暫把 gate.check_reply 改成含 ZZQ1 一律退回：回答產生中畫面看得到第一版「這是含 ZZQ1 的測試回答」（串流中），產生完後該則消失、只剩「第二版：退回後的重寫」→ 雲端網頁版：最後只留重寫版，但產生過程會短暫露出被退回的版本。測完已用 .bak 還原（grep ZZQ1＝0）。VS Code 新對話端到端仍待使用者開新對話時確認。
- 2026-12-22 使用者決定：優化候選③「websearch 結果縮短」不做（「不用」）。0.65.0～0.65.1：雲端改由回答檢查的 claude -p（stream-json 的 rate_limit_event）記用量，雲端實測 usage.json 5h 59%／7d 71%（source=claude-p）。
- （2026-12-24 0.73.1 已確認扣得住：上層 cds-claude.exe、False、False）待新 VS Code 對話自己確認扣住（使用者「我開新對話時會請新對話認證」）：在新對話跑 `pwsh -c "$p=Get-CimInstance Win32_Process -Filter \"ProcessId=$env:CLAUDE_PID\"; (Get-CimInstance Win32_Process -Filter \"ProcessId=$($p.ParentProcessId)\").Name; $p.CommandLine -match '--include-partial-messages'"`，上層要是 cds-claude.exe、第二行要是 False；`py -3 -c "import sys,os;sys.path.insert(0,os.path.expanduser('~/.claude/claude-dev-system/tools'));import gate;print(gate._streams_live())"` 要是 False。
- 2026-12-22 23:0x 0.66.0（使用者：「請想辦法讓第 4 項用量提醒在沒有 .credentials.json 的雲端也能讀到用量」）：Duet 主機有 `claude` 2.1.355、沒有 `.credentials.json`，原本只能等回答檢查剛好叫 `claude -p` 才記得到用量。改成 usage_guard 讀不到端點時自己叫 `gate.py usage`（haiku、只回 1，讀 `rate_limit_event`）：`--print` 當場等，hook 在背景跑，每個 checkTtl 最多一次；`CDS_USAGE_CLAUDE_P=0` 可關。電腦實測約 3.8 秒、0.00008 美元；Claude Code 雲端用分支實測 `--print`（5h 27%／7d 88%，usage.json 更新）與 hook 背景（14:59:20→14:59:30 更新）都成功。全套測試因記憶體不足沒跑（延後清單 #36），相關 7 個測試檔都通過。Duet 要在頻道環境 Setup script 加安裝指令才會每次自動裝。
- 2026-12-22 23:5x 0.66.1（使用者：「為什麼你傳過的字我vs code都看不到?出現一下就消失了」）：0.63.0 只改了 Stop（扣不住時要「更正：」），MessageDisplay 沒跟著改，沒通過的回答仍被清空；改成 held=False 時照原文顯示。已發版、本機 update、verify 無 ❌。
- 2026-12-23 01:xx 0.67.0（草稿先檢查，不用重開）、0.68.0（沒登入的雲端改問自己的主機讀用量，usageRelay 設定在使用者的 dispatch-config.json 與 secrets 副本，權杖到期前 30 天提醒）。寫 0.68.0 測試時一度覆蓋本機 dispatch-config.json，已從 secrets 備份還原並加上 usageRelay；test_gate 的 Base 改連 HOME 一起換到暫存。全套測試沒跑（延後清單 #36），相關測試檔都通過。
- 2026-12-23 01:xx 0.69.0（檢查要驗得出錯：規則＋回答檢查 F 類）、0.70.0（規則與語言設定改了，正在跑的對話下一次工具呼叫就生效；拿掉不實的「要重開對話」）。這場已在跑的 VS Code 對話逐項實測即時生效：exe 更新路徑（下載 main＋視窗套用函式）、install.py update、設定視窗用量提醒開關（關→不提醒、開→同一次呼叫就提醒）、settings.json hook／env／skillOverrides、新增 skill、規則更新提醒、語言設定變更提醒；測完設定檔都還原並逐位元組比對。不能即時的：新登記的 MCP 伺服器（Claude Code 對話開始時固定清單；這台目前沒登記 MCP）。Duet 驗證：0.69.0、usageRelay、經東京主機讀到用量（來源 relay）。全套測試 812 個通過（跳過 4）。
- 2026-12-23 03:0x 0.71.0～0.71.3：①使用者說做完／決定就提醒記交接、提示詞對照待驗證、分環境驗證、測試不改真實設定（aaa／zzz 快照）、長工作先講；②已在跑的雲端對話每小時背景跑 cds-cloud-setup.sh start（實測舊雲端對話停在 0.65.1）；③省 token：回答檢查依據不送重複 hook 提醒（8 場涵蓋相同、字數少 5%）、【回答先檢查】每場一次＋退回後一次、規則檔只差版本標記不提醒（更新到 0.71.3 時實際沒再跳）。實測 gate.log：回答檢查 146 次、約 5.36 美元、平均輸入 14,914 token。新開 Default 雲端對話實測 0.71.2：用量經 claude -p 讀到、規則在、cloud-update 狀態檔產生、hook 有跑。全套 819 通過。Duet：claude 是 `claude mcp serve`，hook 不執行 → Stock-web docs/claude-rules/duet.md＋docs/bridge 信箱；Andy 已傳長期指示給 Duet、開 pc-inbox（worktree）、同意登入時背景自動啟動（工作排程器「Claude pc-inbox」，conhost --headless；同資料夾只能一個，待 Andy 關手動視窗後由排程接手）。
- 2026-12-23 12:3x 0.71.4～0.71.6：①Duet 回報掛上 secrets 後用量中繼仍失敗（容器沒有 ssh-keygen）→ 0.71.4 雲端 install 與每次 start 缺就 apt 裝 openssh-client、usage_from_relay 缺工具寫 log；Duet 手動裝後經東京主機讀到 5 小時 5%、7 天 12%。②Andy「你怎麼又在更正了？全域優化系統到底有沒有用啊」→ 0.71.5 壓縮後再提醒一次草稿先檢查（0.71.3 改每場一次後被摘要掉）。③驗證時雲端實測 0.71.5 主機的 ~/.claude/cds-cloud-setup.sh 仍是 12/22 版（更新只換本體不換開機腳本）→ 0.71.6 start 更新後換掉自己重跑、hook 每次先用 ~/.cds-src 那份換掉舊腳本；雲端「Claude 開發系統診斷檢查」實測（Andy 同意後）：第一次 start 0.71.5→0.71.6，下一次工具呼叫 hook 換腳本（need_ssh_keygen 0→4），第二次 start 04:23:21 apt 自動裝 openssh-client，/usr/bin/ssh-keygen 在。全套 823 通過（略過 3；Andy 說不用管 3 GB 門檻）。pc-inbox：Andy 要電腦直接關手動視窗，已由排程背景接手（conhost --headless＋claude remote-control）。待驗證：全新主機第一次安裝（Duet 第 3 批）、Duet 直接傳訊息給 pc-inbox（Duet 第 4 批）。
- 2026-12-23 19:3x 0.71.7～0.71.9：①使用者「我不管在哪邊交代一件事，你們全部都要能完全搞清楚前後文及狀況…全自動化」「做甚麼事都要讓電腦、雲端、duet都知道」→ 0.71.7 core.md「電腦、雲端、Duet 互通」：共用任務板 Stock-web docs/bridge/TASKS.md（各 Claude 現在在做、進行中、已完成）。②「不是你間隔時間去看」「你們的共用溝通地方有傳訊息就要馬上了」「這樣會消耗token嗎?」「你不能用沒時效的工具嗎?」「可以用在全專案」→ 0.71.8 tools/bridge.py（say／listen --once）＋channel；訊息走 Cloudflare Worker stockweb-mis /bridge（Durable Object 免費方案，ntfy 共用 IP 被 429 改掉），電腦、雲端排程新主機、Duet 三邊實測即時收到。③「要放在背景執行…完全察覺不到」「好」→ 0.71.9 channel 包成本機外掛 bridge@cds-local（tools/bridge-plugin/，來源指安裝目錄），系統設定 C:\Program Files\ClaudeCode\managed-settings.json 寫 channelsEnabled＋allowedChannelPlugins（Andy 按 UAC），工作排程「Claude bridge channel」登入時 conhost --headless 背景啟動；實測 19:15、19:20 背景對話收到推送並自己 bridge.py say 回覆，視窗代號 0。全套 829 通過。新電腦步驟在 docs/cloud.md「共用訊息管道」與 Stock-web docs/SETUP-NEW-DEVICE.md 3-6。
- 2026-12-23 19:3x 補：外掛 user 範圍會讓每場對話都帶起 bridge（多連線、說明文字耗 token）→ user 範圍停用，只在 Documents\Claude\bridge-home 專案設定啟用，背景排程工作目錄改 bridge-home；實測 19:33 背景收到並自己回覆，Stock-web 一般對話 `claude mcp list` 已沒有 bridge。docs/cloud.md 同步。
- 2026-12-23 19:5x 0.72.2（電腦 Claude 經共用訊息回報：Documents\Claude 的視窗無限迴圈）：`bridge_status` 結束時沒看這輪是不是 channel 叫醒的，照送「這輪做完」，又叫醒沒過濾 status 的舊收訊程式，19:48 起約每 3 秒一筆。改成這輪送過「開始」才送「做完」（state/bridge-turn.json）。新測試對舊程式失敗、對新程式通過；全套 832 通過（略過 4）；本機 update＋verify 全部通過；`bridge.py recent` 最後一筆 19:52:53，更新後停止。**未做**：commit／push／Release（等使用者同意）；還在跑舊版收訊程式的視窗仍會被 status 叫醒（不再循環），重開該視窗才會換新版。
- 2026-12-23 20:1x 雲端對話整理：Andy「不用的你都可以直接刪掉了」→ 留「Claude 開發系統診斷檢查」當叫醒 Duet 的中繼（Andy 已在它那裡開「一律允許傳送訊息」；20:02 實測 send_message delivered、Duet 主頻道 5 秒醒來）；刪除（或封存）「Oracle VM SSH 連線診斷」與三場一次性雲端排程測試對話（請中繼對話用 claude-code-remote 工具執行）。雲端排程本身 API 不能刪，三個一次性排程已跑完停用。
- 2026-12-23 20:2x Andy 決定：「我不要中繼站，我要你直接能跟duet，給我做到就對了，然後把所有雲端對話都刪了，讓之後都不會一定需要雲端對話」→ 不再用「Claude 開發系統診斷檢查」當中繼；雲端對話全部刪（電腦與雲端對話都沒有刪除對話的工具，中繼對話只有 archive_session，要由 Andy 在 claude.ai/code 刪）；電腦直接叫醒 Duet 改用 SendMessage 傳到 Duet 主頻道的對話（cross_session_inbound=available），待 Andy 提供 Duet 對話 id 後實測。
- 2026-12-23 20:3x Andy「用阿」→ 電腦 Claude 用 Chrome 在 claude.ai/code 刪除全部雲端對話：Oracle VM SSH 連線診斷、Claude 開發系統診斷檢查（工作階段刪除），cds 全新主機首次安裝驗證、共用訊息管道雲端實測、duet-relay 中繼實測（連同排程一起刪）；之後側欄只剩電腦上的 bridge-home、ai-search-fetch 部署設定、pc-inbox，排程頁空白。API 仍列兩個 12/12、12/19 系統建立的 limit_wake 一次性排程（已停用、UI 看不到，不是這次建的）。
- 2026-12-23 20:4x Andy「我同意阿」（同意發布狀態回報迴圈修正）→ 0.72.2 的修正併進 0.72.3 推上 main 並發布，並傳訊通知修它的 Claude；0.72.3 另把【回答先檢查（hook）】改成每則都給一行短提醒（Andy：「要修的話就幹他媽的送出前就修完阿」）。電腦直接傳 Duet：SendMessage 名稱傳不到、ListAgents 沒有 Duet；SendMessage 規則禁止向使用者要 id，所以不再請 Andy 貼 id。
- 2026-12-23 21:4x 電腦主動叫醒 Duet 通了：Andy「做」→ SendMessage 找不到 Duet、電腦建排程接續 Duet 對話被伺服器拒絕（agent_routine_persist_pinned），照伺服器說的請 Duet 自建 pc-wake（trig_01YMucB9c84WP1zWUAKThRez，第 12 批）；21:33:49 電腦 RemoteTrigger run，Duet 21:34:50 bridge-say「pc-wake 叫醒成功」。0.72.4 寫進 core.md 與 channel 說明。測試用排程 pc-to-duet 叫醒測試及其雲端對話已用 Chrome 刪除。
- 2026-12-24 02:3x 0.73.0（Andy：「這樣是治標不治本，應該要讓 bridge-home當你與duet還有雲端之間的橋樑，讓彼此隨時都知道現在其他claude在幹嘛才對吧」）：狀態改送完整原話與結論（各最多 600 字、去系統文字、遮疑似金鑰、被退回的回答不送）；bridge-home 收訊外掛 1.3.0 即時存 `state/bridge-recent.json`；hook 帶入【其他 Claude 現況（hook）】。同日 Andy「好，都做」：pc-inbox 停用（排程移除、對話刪除）、斷線的舊 bridge-home 刪除、bridge-home 排程改跑 `bridge-home\start.cmd`（`--continue` 接回同一個遠端對話，重啟 3 次 id 相同，不再留下離線的舊對話）。待驗證：真正重開機一次、雲端帶入現況。
- 2026-12-24 02:4x 0.73.1：Duet 被問「電腦現在正在做甚麼?」答「不確定做完沒」→ 背景通知回合的結論漏送、對話名稱隨 cd 變，兩個都修。Andy 自己把 bridge-home 設成自動模式（start.cmd 加 `--permission-mode auto`），排程重啟驗證生效；「如果不會用到的話，就都刪掉」→ 刪 Stock-web 8 個舊分支、2 個舊 worktree、`as` 公鑰副本與 oracle 的 __pycache__。
- 2026-12-24 0.74.0（claude-dev-system 頻道的雲端 Claude；Andy：「那4項都做…0.54改版之後…全都改善…解決token消耗變快的問題，也要確保新增的每項功能或工具都要保有原本的品質與功能」）：三份工作（逐版檢查、省 token、四項待辦）合併，明細見 CHANGELOG 0.74.0。
  - 決定：檢查用的 Sonnet、判定標準、兩道關卡都不動，只減少請求次數和重複內容。`gate.py quick … && 指令` 只放行純 `&&` 串接，其餘照擋。只有 source 含 bridge 的 channel 訊息算自動，其他 channel（例如 telegram）可能是使用者本人，照舊當使用者的話。
  - 電腦實查（bridge-home 回報）：08:04:36 開機，bridge-home 對話接回同一場；收訊外掛 08:05:25 啟動時網路沒通、之後沒重試，Duet 08:40、08:53 的訊息沒送進去 → 外掛 1.4.0 修。
  - 測試限制：`tests/test_bridge.py` 的重連測試用本機假中繼，沒有在真的睡眠、開機情況下測。
  - 待驗證（電腦）：①更新到 0.74.0 後 `claude plugin update bridge@cds-local`、重啟 bridge-home，下次重開機看外掛有沒有自己接上；②開著 VS Code 對話時更新，再跑 `gate.py vscode-setup`，不可出現「寫不進去」；③`CDS_WINDOW_TEST=1` 跑 `py -3 -m unittest tests.test_gui_window`；④真的 YouTube 自動字幕有沒有重複；⑤更新後實際 token 用量有沒有降。
  - 待驗證（雲端）：新開的雲端對話有沒有帶入【其他 Claude 現況（hook）】。
- 2026-12-24 0.75.0（claude-dev-system 頻道的雲端 Claude；Andy：「先手動換一次」→「要，重置後再做」）：bridge-home 自動換新對話，`tools/bridge_home.py`（run 看守／ready／status）＋ Stop hook【交接後換新對話（hook）】＋ dispatch-config `bridgeSwap`。只交 patch（/mnt/project-files/cds-auto-swap/），沒推 main、沒發版、沒動電腦。
  - 決定：換由看守程式做，不靠其他對話傳話；交接由 bridge-home 自己寫（hook 請它寫）；訊息不漏靠換之前記下收訊外掛讀到哪一則、關掉舊的後改回去；啟動改用 `--resume <記下的那場>`，失敗接回舊的後重開機也不會接到失敗的那場。
  - 待驗證（電腦）：①`taskkill /T` 會一起關掉收訊外掛；②PowerShell 查得到 `--remote-control bridge-home` 的程序；③`--resume <id>` 搭 `--remote-control` 是否沿用同一個遠端對話；④排程「Claude bridge channel」停止時看守與 claude 有沒有一起結束；⑤真的換一次：新對話讀交接、外掛只有一條連線、換的期間送的訊息有補到。
  - 12/24 20:18 電腦實測換成功（46,864 vs 112,432 token、沒漏訊息、外掛一條）。還沒測到（①～④沒逐項記錄）：換失敗接回舊的、換到一半有訊息進來。
- 2026-12-26 0.75.1（claude-dev-system 頻道的雲端 Claude；Andy 12/24：「可以，重置後再做」，12/26：「發布並安裝」「你可以用你的雲端電腦先測試看看嗎」）：補 0.75.0 兩個缺口，明細見 CHANGELOG 0.75.1。雲端用真的程序實測（claude 用假程式）10 種情況後發布；patch 與說明在 /mnt/project-files/cds-auto-swap/0.75.1/。
  - 決定：7 天門檻 90 跟 usage_guard 的 nearSevenDay 一樣；原本 start.cmd 最後一行的「接不回就開新的」移進看守（仍在看守底下）；看守只有意外結束才回 1，start.cmd 改成重跑看守、不直接開 claude；claude 出錯結束看守重開，1 小時最多 3 次，避免無限重開；換之前等 10 秒（實測重現剛收到的訊息會漏）。
  - 雲端實測過：7 天 95% 不換、降到 50% 換成功；`--resume` 出錯改開新的且記成目前這場；claude 一直出錯重開 3 次後停；正常結束不重開；看守被強制關掉後下次關掉留下的那場；換到一半出錯／看守被關掉都接回舊的、收訊位置不變；新對話沒回應接回舊的；換的時候送來的訊息由新對話收到；交接後剛收到的訊息不漏。
  - 待做：電腦開機後更新 → start.cmd 從看守那行到結尾換掉（docs/cloud.md）→ 重開 bridge-home。
  - 待驗證（電腦）：①真的 claude 的 `--resume` 接不回時 30 秒內改開新的；②工作排程（conhost --headless）下 start.cmd 的重跑（Windows CI 測了 cmd 直接跑；CI 的 conhost --headless 連一行 echo 都不跑，測不到）；③0.75.0 那兩項（換失敗退回、換到一半來訊息）在電腦上實際發生時的樣子。
- 2026-12-27 0.75.2（claude-dev-system 頻道的雲端 Claude；Andy 12/24：「開測試對話」，12/27：「發布並安裝」）：雲端新對話實測沒帶入其他 Claude 現況，原因是那場沒掛 secrets、讀不到權杖；修成掛好後同一輪就補上。另修電腦 Claude 回報的 yt-dlp 字幕把連講兩次的句子併掉。明細見 CHANGELOG 0.75.2，patch 在 /mnt/project-files/cds-0.75.2/。
  - 決定：由 hook 帶、腳本只存檔不印，看過的不會再帶第二次；電腦照舊只在使用者傳訊息時帶。
  - 待驗證：見 PROJECT-STATUS〈待驗證〉兩項。
