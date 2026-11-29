---
name: cds-agent-dispatch
description: 派 agent 前選模型與努力程度、寫齊派工規格。呼叫 Agent 工具前使用；專案有自己的派工 skill 時以專案版為準。
---

> 0.37.0 前的完整 description（精簡後搬到這裡，內容不變）：派 agent 前決定模型（opus／sonnet／haiku）與努力程度（low／medium／high／xhigh）並寫齊派工規格。任何專案在呼叫 Agent 工具派工前使用；專案若有自己的派工 skill，以專案版為準。


# 派工模型與努力程度（通用版，claude-dev-system）

## 第一步：判斷任務類型（取最高風險的一項）
讀 `dispatch-config.json` 的 `modelTable`（先讀專案 `.claude/dispatch-config.json`，再讀 `~/.claude/claude-dev-system/config/dispatch-config.json`，都沒有就用下表）：

| 類型 | 模型 | 努力 |
|---|---|---|
| A 改核心業務規則、AI 回答流程／提示詞 | opus | high |
| B 多分支合併、解衝突 | opus | high |
| C 研究設計（事先登錄、診斷失敗、重設計；只換參數重跑用 medium） | opus | high |
| D 跨模組新功能（規格已寫清楚） | opus | medium |
| E 單一模組、規格明確的修正 | sonnet | medium |
| F 實際操作驗證 | sonnet | medium |
| G 資料抓取／回填（來源格式已知） | sonnet | medium |
| H 唯讀盤點、整理報告（只列清單用 haiku low） | sonnet | low |
| I 查狀態、grep、讀單一檔 | 不派，自己做 | — |

升級一格：同類已失敗過、影響所有使用者、需跨報告取捨、牽涉權限／隱私。降級一格：規格已寫死、只動文件或測試期望值、重跑既有腳本。

## 第二步：看用量
`python ~/.claude/claude-dev-system/hooks/usage_guard.py --print`。接近門檻時 C、D 降為 opus medium 或 sonnet；超過門檻只派必要的 A、B，其餘排隊。並行數依設定檔 `concurrency`（0.7.0 起為一段文字說明，沒有方案概念）（專案另有規定從專案）；用量調整的百分比見 `dispatchUsageAdjust`。

## 第三步：填參數與規格
- Agent 工具的 `model`、`effort` 照表填（不支援 effort 的版本就省略）。
- 派工第一行：「（模型／努力程度：X／Y，理由：類型 Z）」。
- 規格七要素：背景與原話、證據、修法方向、不能破壞的行為、可量化驗收、協調資訊、時限＋回報格式（「進度 已完成/總數｜預計還需 N 分（依據）」，交完最終報告就結束）。
- **固定條款四條（每份派工照抄，0.16.0；第 4 條 0.21.0）**：
  1. 交最終報告前確認自己開的背景程序（含 until／while 等待迴圈、tail、回測、測試、伺服器）全部結束，依自己記下的 PID 或埠號結束、不整批結束 node／bash；結束不了的寫進報告。
  2. 重型程序（回測、全套測試、build、影片轉逐字稿）開跑前用 `py -3 ~/.claude/claude-dev-system/tools/resgate.py run --project <專案> --desc "<工作>" -- <要跑的指令>`（優先；夠才執行、exit code 透傳；`wait` 仍可用，但後面不可接管線；前景 timeout 600000，先 `resgate.py check`、不足就把 `run` 放背景執行——它可能等滿 10 分鐘才開跑）；不足（exit 1）就不跑，報告寫「記憶體不足、沒有執行」（已登記延後清單）。門檻只讀 dispatch-config.json 的 `resourceGate`，不在派工說明寫數字。
  3. 暫存檔寫在 scratchpad 底下自己的子資料夾 `<agent 名稱或任務代號>/`，不寫在根目錄（11/8 共用 scratchpad 被別的 agent 覆蓋 head.md／tail.md）。
  4. （0.21.0）寫明「在 `<絕對路徑>` 工作，commit 到分支 `<名稱>`」或「不 commit，只交 patch」；派工前先 `git branch --show-current`（agent 的工作目錄繼承主對話當下位置；11/10 Stock-web 有 agent 因此 commit 到部署分支）。
- **這份工作一定要守的規則與相關記憶，逐條寫進派工說明**（0.21.0）：agent 拿得到 CLAUDE.md 與 MEMORY.md 索引，拿不到回覆語言設定、記憶內文、Stop 守門；實測寫進派工說明的規則幾乎都照做，只在 CLAUDE.md 的常被略過。SubagentStart hook 會自動補一份保底清單、交報告時另有守門核對五項並退回一次（0.22.0），都不取代派工說明。收報告時自己核對結論、數字出處與 commit 分支後才轉給使用者。
- 細則：`~/.claude/claude-dev-system/rules/agent-dispatch.md`〈派工固定條款〉〈agent 開工時實際拿到什麼〉〈重型工作與延後清單〉。

## 第四步：事後校正
返工（模型太弱）或浪費（太強）時記一句；同類連 2 次返工升一格、連 3 次輕鬆完成試降一格，改 dispatch-config.json。
