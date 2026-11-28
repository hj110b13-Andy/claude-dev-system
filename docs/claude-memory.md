# Claude 記憶匯出（claude-dev-system）

這份是 Claude Code 在原開發電腦上記下的「本機記憶」（`~/.claude/projects/<專案路徑>/memory/`）的匯出。官方文件寫明 auto memory 只存在那台電腦、不會同步到其他電腦（https://code.claude.com/docs/en/memory），所以換電腦時靠這份接續。

- 匯出時間：2026-11-28（之後新增的記憶不會自動寫進來；要更新就請 Claude「重新匯出記憶到 docs/claude-memory.md」）。
- 讀法：每一條是一個使用者偏好、回饋或專案事實；`[[名稱]]` 指同一份裡的另一條。與 `CLAUDE.md` 衝突時以 `CLAUDE.md` 為準。
- 共 4 條。

## env-agent-worktree-and-report-files

> 這台電腦上 Agent 工具的 worktree 隔離會被拒絕、subagent 不能寫 .md 報告檔；派工時的替代做法（類型：reference）

這台電腦（Windows，工作目錄是小寫磁碟代號 `c:\Users\...`）派 agent 時的兩個環境限制，2026-11-12 全方位健檢時實際遇到：

1. **Agent 工具的 `isolation: "worktree"` 會被拒絕**：錯誤訊息是「Refusing to use … as an isolation worktree: git resolves its working tree to C:/…」（把 `c:` 與 `C:` 當成路徑不一致），而且會留下鎖住的空 worktree 與 `worktree-agent-*` 分支，還是從 origin 的 HEAD 開、不含本機未推的 commit。
   - 替代：自己 `git worktree add .claude/worktrees/<名稱> -b <分支> <commit>`，派工說明第一段寫明絕對路徑與分支，並要求「每個 Bash 指令開頭先 cd 到 worktree」（agent 的 shell 起始位置是主工作目錄）。做完 `git merge --squash` 再 `git worktree remove`。
   - 被拒絕後留下的空 worktree 要先確認沒有改動再 `git worktree unlock`／`remove` 與刪分支。

2. **subagent 用 Write 寫 `.md` 報告檔會被擋**（「Subagents should return findings as text, not write report files」）。派工規格不要要求寫 findings.md；直接要求「最終回報用文字交、長度不限」，由 main 自己把報告存檔（對話會被壓縮，agent 的長報告要馬上存成檔）。腳本、輸出檔等其他副檔名不受影響。

相關：要把同一份長派工規格交給接手的 agent 時，可以從 `~/.claude/projects/<專案>/<session>/subagents/agent-<id>.jsonl` 的第一則 user 訊息取出原規格存成檔，新 agent 用 Read 讀（`tasks/<id>.output` 是空的，不能用）。

## feedback-bash-heredoc-escapes

> 在這台機器用 Bash 工具的 heredoc 寫含反斜線跳脫（\n、\x、\\.）的 Python 補丁會被吃掉變成真的換行；多行補丁改用 Write 工具寫成 .py 再執行（類型：feedback）

Bash 工具的 heredoc（即使 'EOF' 單引號）會把內容裡的 `\\n`、`\\x`、`\\\\.` 這類反斜線序列處理掉，補丁腳本寫進檔案後出現真正的換行或遺失反斜線，造成 SyntaxError（2026-11-01 在 claude-dev-system 連續踩兩次：gui.py 的對話框字串、test_gui_model 的 bytes 字面值）。

**Why:** 這個環境的 Bash 工具在送出前會轉換反斜線跳脫，與原生 bash 行為不同；`${PIPESTATUS[0]}` 之類也偶爾被改寫。

**How to apply:** 超過幾行、或含任何反斜線的補丁，一律用 Write 工具寫到 scratchpad 的 `patchN.py`，再用 Bash 跑 `py -3 patchN.py`；字串裡要換行用 `chr(10)`、反斜線用 `chr(92)`。Edit 工具對單點替換也安全。相關：[[rules-must-be-decidable]]

## feedback-no-pipe-before-and

> 測試或閘門指令後面接管線再接 && 會蓋掉失敗的 exit code；先把 exit code 存進變數再判斷（類型：feedback）

跑測試、記憶體閘門、build 這類「失敗就不該往下做」的指令時，不可寫成 `指令 | tail -N && 下一步`：管線的 exit code 是最後一個指令（tail）的，前面失敗也會變成 0，後面的 commit／update／發版照跑。

**Why:** 2026-11-11 同一天犯兩次。第一次 `resgate.py wait … | tail -3 && unittest`，閘門回報記憶體不足（1.9 GB < 3 GB）卻照樣跑了全套測試；第二次 `unittest … | tail -4 && git commit && install.py update`，有 1 項測試失敗卻照樣 commit 並更新了安裝副本。兩次都是事後看輸出才發現。

**How to apply:** 輸出導到檔案、exit code 存變數再判斷：`指令 > "$TMP/x.log" 2>&1; rc=$?; tail -3 "$TMP/x.log"; if [ $rc -eq 0 ]; then 下一步; fi`。記憶體閘門用 `resgate.py run --desc "<工作>" -- <指令>`（閘門沒過就不會執行）。不要為了少看輸出而接 `| tail`。讀 `~/.claude.json` 的 MCP 設定時也不要印 url（tavily-key 的網址帶金鑰）——只印名稱與指定欄位。相關：[[feedback-bash-heredoc-escapes]]

## feedback-rules-must-be-decidable

> 寫給 Claude 的規則要用可判定的觸發條件（次數、關鍵字、來源類型），不能用「搜不到」「不夠細」這種形容詞——使用者兩次實測都證明暗示型規則會被忽略（類型：feedback）

寫進 CLAUDE.md／rules 的規則，條件要能逐字判定：「同一事實內建查 2 次仍無具體值」「結果含『請電洽』」「台灣在地事實直接用 X 起手」，而不是「搜不到時改用」「必要時換工具」。

**Why:** 2026-10-26 使用者實測兩次：(1) 天氣該用 Open-Meteo 還是中央氣象署，規則只有暗示，Claude 判斷不穩；(2) 旅遊規劃時內建 WebSearch 查 20 多次回「查不到、建議打電話」卻不切換 parallel／exa／tavily，使用者一問才切，各打 1–2 次就查到。使用者原話：「規則裡『暗示』和『明寫』差很多」。兩次都是改成可判定條件後才解決（claude-dev-system 0.4.0／0.4.1）。

**How to apply:** 在 claude-dev-system 或任何專案加規則時，先問「Claude 看到什麼訊號會知道這條規則觸發了？」答不出具體訊號就重寫。同時寫「禁止的回報方式」（例如未用 MCP 前不可說「查不到建議打電話」），比只寫「應該用」更有效。相關：[[claude-dev-system-web-sources]]
