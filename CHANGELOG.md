# 變更紀錄

格式：語意化版本（主.次.修）。主版號變動＝manifest 或設定結構不相容；次版號＝新增規則／skill／工具；修訂號＝修正。

## 0.75.2（2026-12-27）

使用者 12/24：「開測試對話」（驗證雲端對話會不會帶入其他 Claude 的現況）。12/27 在有開機腳本的 Default 環境實測：第一則訊息沒有帶入。

- 雲端帶入現況（`installer/cloud/cds-cloud-setup.sh`、`hooks/usage_guard.py`）：原因是開新對話選了專案時不會掛 secrets，`bridge.py` 讀不到權杖。改成 Claude 照【雲端金鑰（hook）】掛好 secrets、重跑 `start` 時，腳本順便抓好現況，hook 在同一輪的下一次工具呼叫就帶入（每場一次，只在雲端）；一開始就有掛的，第一則訊息就有。抓不到時清掉「5 分鐘內不再試」的記號，下一則訊息馬上再試。沒掛 secrets 之前還是帶不進來。
- 影片字幕（`tools/video.py` 的 `_vtt_parse`，yt-dlp 路線）：同一句緊接著講兩次，或下一句開頭重複上一句時，原本當成逐字長出來的字幕併成一次（電腦實測影片 5--BfvwPlBA 12:10「the fourth element」少 3 個字）；上一句還留在畫面上面那行時不再併。
- 測試：`tests/test_cloud_status.py`（5 項，真的跑開工腳本、bridge.py 和 hook，只有 gh 和對外連線是假的）、`tests/test_video_online.py` 加 1 項；對 0.75.1 的程式會失敗。
- 還要實測：發布後在雲端開新對話再驗證一次；電腦用真的影片再比對一次字數。

## 0.75.1（2026-12-26）

使用者 12/24：「可以，重置後再做」（雲端回報 0.75.0 兩個缺口：自動換不看 7 天用量；看守出錯時 start.cmd 最後一行會開一場不會自動換的 bridge-home）。

bridge-home 自動換新對話補兩個缺口（`tools/bridge_home.py`，`tests/test_bridge_home.py` 新增 18 項）
- 7 天用量：`bridgeSwap.maxWeekUsagePct`（預設 90，同 usage_guard 的 nearSevenDay）。7 天用量到了就不換，hook 也不請它寫交接（可能好幾天都不會換，省 token）；重置時間已過的舊數字不算。12/24 20:18 實際換的時候 7 天 99%，0.75.0 只看 5 小時沒擋到。
- 看守出錯不留下沒人看守的對話：檢查出錯記 log 照常看守（連續 5 次送一則訊息）；換到一半出錯或看守被關掉，下次（或當場）把收訊位置改回換之前、接回舊的那場、算一次失敗；`--resume` 30 秒內出錯結束改開新的（原本 start.cmd 最後一行做的事，移進看守裡）；claude 出錯結束由看守重開，1 小時內最多 3 次，之後停下並送訊息；啟動前先關掉不在看守底下的 bridge-home，同時只留一個。
- 結束碼：已有看守在跑、claude 正常結束、放棄重開都回 0；只有看守意外結束回 1。`start.cmd` 最後一行改成隔 60 秒重跑看守（最多 5 次），不再直接開 claude（要在電腦上改，寫法見 docs/cloud.md）。
- 雲端真的程序實測（使用者 12/26：「你可以用你的雲端電腦先測試看看嗎」；claude 用假程式代替）找到兩個問題並修好：①收訊外掛記下讀到哪一則後約 1.5 秒才把訊息送進對話，這段時間剛好換會漏掉那則：換之前等 10 秒，收訊位置或對話紀錄有變就這次不換；②Linux 找 bridge-home 程序時把開場提示裡有 bridge_home.py 字樣的那場漏掉（Windows 照程式名找，不受影響）：只看程式名。`tests/test_bridge_home_real.py` 開真的程序測：Windows 的 PowerShell 查程序、taskkill /T、docs/cloud.md 的 start.cmd 重跑段（cmd；conhost --headless 在 GitHub 的 Windows 機器上連一行 echo 都不跑，跳過，要在電腦上看）。
- 還要在電腦實測：真的 claude 的 `--resume` 接不回時改開新的、工作排程下的 start.cmd。

## 0.75.0（2026-12-24）

使用者：「先手動換一次」（bridge-home 14:45 手動換成功，每步重讀約 21.9 萬 → 4.6 萬 token）→「要，重置後再做」（雲端提議：閒置且超過 15 萬 token 時才換）。

bridge-home 太長自動換新對話（`tools/bridge_home.py`，`tests/test_bridge_home.py`）
- `start.cmd` 改跑看守 `bridge_home.py run -- <原本的參數，去掉 --continue>`：記下目前是哪一場，啟動時用 `--resume` 接回那場。
- 對話超過 `bridgeSwap.contextK`（預設 150 千 token）時，Stop hook【交接後換新對話（hook）】退回一次，請 bridge-home 更新 HANDOFF.md 並跑 `bridge_home.py ready`；30 分鐘內不重複請。
- 看守每分鐘檢查，全部符合才換：交接在最後一則輸入之後寫好、閒置 5 分鐘、最後一則已回答完、沒有在跑的背景工作、最後一句不是問句、5 小時用量 < 90%、距上次 ≥ 6 小時、24 小時內 < 3 次、比這場開頭多 5 萬以上、上次失敗已過 24 小時。
- 換：關掉舊的（連同收訊外掛與沒關乾淨的 bridge-home）→ 收訊外掛讀到哪一則改回檢查當下的值（換的期間的訊息由新的那場補收）→ 開新對話讀交接接手 → 3 分鐘內有回應才算成功，否則關掉新的、`--resume` 接回舊的。
- 換好送狀態訊息（新舊遠端對話 id），失敗送一般訊息；舊對話不刪。`bridge_home.py status` 看還差哪個條件；`bridgeSwap.enabled=false` 或 `CDS_BRIDGE_SWAP=0` 關掉。
- 只在雲端用假程序測過；Windows 的關程序、查程序、`--resume` 接回遠端對話要在電腦實測。

## 0.74.0（2026-12-24）

使用者：「然後那4項都做，還有最近從0.54改版之後，更新的很多版本，你幫我看看有沒有甚麼不完善或是還是會有問題的地方，全都改善，另外就是我發現0.54之後token消耗得比較快，你去實際看看，並解決token消耗變快的問題，也要確保新增的每項功能或工具都要保有原本的品質與功能」。

省 token（檢查模型與判定標準不變）
- 同一件小事（讀檔、改一行、跑一次、回報）主對話請求 8→4 次、Sonnet 檢查 3→2 次（雲端照劇本模擬，token 為估算）：確認和改檔放同一則訊息；`gate.py draft -` 直接從標準輸入收草稿；draft 一次查完格式、來源與內容。`gate.py quick … && 指令` 只用 `&&` 串接時一次通過，`;`、`|`、`||`、`&`、換行仍擋。
- 規則檔更新只給改了的幾行；Duet 的提示只取使用者原話；檢查用的工具紀錄不重送相同內容；core.md 精簡，原文移到 core-detail.md。
- 對話滿 300 千 token（`newSessionContextK`，設定視窗可改，0＝關閉）和之後每滿一倍提醒開新對話：電腦實際用量約四分之三是重讀長對話。

0.54.0～0.73.1 逐版檢查，修 22 項（重現方式在 tests/test_review_074.py）
- 動手前確認：同一行提到 gate.py 就整行放行、heredoc 同行後面的指令沒查、`git checkout -- .`／`git restore`／`git clean -f`／`git -c … push` 沒擋、PowerShell 結尾反斜線讓後面指令被當成文字、審查期間使用者又說的話被蓋掉。
- 回答檢查：退回滿 3 次後自動回合不再檢查、可能超過 hook 180 秒被砍、接續舊對話沿用舊的「扣不扣得住」、草稿補查證據後仍不過、草稿自己寫的網址算成打開過、邊產生邊顯示時過程說明的檢查結果沒送回。
- VS Code：啟動小程式使用中無法更新、單行或有註解的 settings.json 改錯。
- 雲端：每次開工蓋掉個別關掉的設定、設定檔與金鑰檔寫到一半會壞、紀錄檔無限長大。
- 互通：共用訊息被當成使用者說的話、自己送的訊息又回來、抓不到現況時每則訊息多等最多 5 秒、遮金鑰誤遮與漏遮 `Bearer`。
- 其他：過期對話紀錄沒清、交接提醒誤判、論文版面翻譯存檔中斷會壞檔、影片工具 ffmpeg 沒有時限、文件寫 7 個 hook 事件（實際 8 個）。

收訊外掛 bridge 1.3.0 → 1.4.0（12/24 08:04 開機、08:05 外掛啟動時網路還沒通，08:40、08:53 的 Duet 訊息都沒送進 bridge-home）
- 讀不到權杖就 2 秒到 1 分鐘重試；連線斷了 2 分鐘內發現並重連、補上漏掉的訊息；這場對話自己 `say` 的不送回來。
- 電腦更新後要 `claude plugin update bridge@cds-local` 並重新啟動 bridge-home 才會用到新版。

四項待辦
- 聯網：讀網頁多一個免金鑰備援 Jina（每分鐘 20 次，用到才呼叫）。
- 影片：修自動字幕重複、時間偏移、語言拿錯、舊檔誤用、超過 24 小時的長度；只給影片 ID 也能用。
- 測試：影片線上解析 37 項、設定視窗實際操作 20 項。
- `PROJECT-STATUS.md`、問題清單、相容版本更新到現況。雲端對話帶入【其他 Claude 現況】仍待真的雲端對話確認。

## 0.73.1（2026-12-24）

使用者問 Duet「電腦現在正在做甚麼?」，Duet 答「我看不到它的即時畫面，不確定做完沒」；使用者：「他這樣算能看到並與你溝通了嗎?」。
- 背景工作通知的回合原本會清掉「開始」記號，結論漏送；改成照送結論（不送開始；status 不叫醒 Claude，不會重現 0.72.2 的迴圈，channel 叫醒的回合仍不送）。
- 狀態名稱改用對話開啟的資料夾（CLAUDE_PROJECT_DIR），不再隨 cd 變成別的專案。
- 測試：test_hooks_audit W_BridgeStatus 新增、改寫各一項。

## 0.73.0（2026-12-24）

使用者：「這樣是治標不治本，應該要讓 bridge-home當你與duet還有雲端之間的橋樑，讓彼此隨時都知道現在其他claude在幹嘛才對吧」。
- 狀態內容：原本只送使用者訊息前 60 字，還會被 `<browser_instruction>` 等系統文字佔滿（12/24 01:56 實際發生）；「做完」沒有內容。改成送完整原話與結論（各最多 600 字），先去掉系統文字、遮掉疑似金鑰；「做完」移到回答檢查之後，被退回的回答不送。
- bridge-home 的收訊外掛把最近動態即時存到 `state/bridge-recent.json`（不叫醒 Claude、不耗 token）；沒有外掛的環境用 `bridge.py recent --save`。
- 新 hook 標籤【其他 Claude 現況（hook）】：使用者傳訊息時帶入其他對話、雲端、Duet 上次之後的新動態。
- 外掛 1.2.0 → 1.3.0。測試：test_hooks_audit W_BridgeStatus 三項、test_bridge test_recent_save_writes_feed。

## 0.72.4（2026-12-23）

使用者：「雲端、duet、電腦三者都要」「我要你直接能跟duet，給我做到就對了」「做」。
- 電腦主動叫醒 Duet：SendMessage 找不到 Duet、電腦建排程接續 Duet 對話被伺服器拒絕（「Ask the agent to set it up instead」）→ 請 Duet 自己在 stock-web 頻道建 pc-wake 排程 `trig_01YMucB9c84WP1zWUAKThRez`，電腦用 RemoteTrigger run 觸發。12/23 實測：21:33:49 觸發，Duet 21:34:50 回「pc-wake 叫醒成功」。
- core.md「電腦、雲端、Duet 互通」與 bridge channel 說明加這個用法；外掛 1.1.0 → 1.2.0。

## 0.72.3（2026-12-23）

使用者：「你他媽的怎麼又在一直更正?我不是說過一次講完嗎?要修的話就幹他媽的送出前就修完阿…修好這個問題」。
- 【回答先檢查（hook）】0.71.3 改成每場只提醒一次後，幾輪之後就漏跑 `gate.py draft`，連「更正」本身也被退回、又補更正。改成：第一次（或壓縮、被退回後）給完整說明，之後每則訊息都給一行短提醒（`DRAFT_TIP_SHORT`），更正也要先檢查。
- 一併發布 0.72.2 的修正（狀態回報無限迴圈；之前已在本機裝好、還沒推）。
- 測試：test_gate Reply.test_draft_tip_only_when_screen_streams 改成第二則起給短提醒。

## 0.72.2（2026-12-23）

- 修正共用訊息無限迴圈（12/23 19:48 起實際發生，約每 3 秒一筆「Claude 這輪做完」）：`bridge_status` 開始時會略過 channel 叫醒的回合，結束時卻照送；還在跑舊版收訊程式（沒過濾 status）的視窗又被叫醒。改成這輪送過「開始」才送「做完」（`state/bridge-turn.json` 每場對話一個記號，送完就取走）；背景任務通知的回合同樣不再送。
- 測試：test_hooks_audit W_BridgeStatus.test_channel_turn_sends_nothing（走 main 的 UserPromptSubmit／Stop）。

## 0.72.1（2026-12-23）

- 外掛 bridge 版本號 1.0.0 → 1.1.0：0.72.0 改了 channel（略過狀態），但版本號沒變，`claude plugin update` 回「already at the latest version」、快取還是舊檔（12/23 電腦實測）。之後改 `bridge-channel.mjs` 要一起提高 plugin.json 的版本號（test_bridge 會擋）。

## 0.72.0（2026-12-23）

使用者：「所以你隨時都知道本機在幹嘛嗎?」（Duet 回「大約每小時會知道一次」）「雲端、duet、電腦三者都要，我一開始不就說過了嗎?」。
- hook 自動狀態：每場對話送出訊息、做完一輪時，背景送一筆 kind=status 到共用訊息管道（`bridge_status`；不叫醒任何 Claude、不耗 token；`CDS_BRIDGE_STATUS=0` 關掉；agent 不送）。
- `bridge.py recent [筆數]`：最近動態（各對話的狀態＋訊息），被問「誰在做什麼」或開工前當下查；`say --kind status|msg`。
- channel 略過 status，只有真正的訊息才叫醒收訊的 Claude。
- 測試：test_hooks_audit W_BridgeStatus、test_bridge 帶 X-Kind。

## 0.71.9（2026-12-23）

使用者：「要放在背景執行，讓我跟現在使用一樣沒有差異，完全察覺不到」「好」（同意寫系統設定與排程）。
- channel 包成本機外掛 `bridge@cds-local`（`tools/bridge-plugin/`，`bridge-channel.mjs` 搬進去）。系統設定允許清單登記後，用 `--channels` 啟動不跳開發警告，可以在背景自動啟動；設定步驟寫在 docs/cloud.md。
- 12/23 電腦實測：工作排程「Claude bridge channel」用 conhost --headless 背景啟動，沒有視窗，收到推送並自己回覆。
- 測試：test_bridge 改指新路徑，另加外掛結構檢查（marketplace、plugin.json、.mcp.json 指向 bridge-channel.mjs）。

## 0.71.8（2026-12-23）

使用者：「不是你間隔時間去看，而是去讀有沒有新狀態」「你們的共用溝通地方有傳訊息就要馬上了」「這樣會消耗token嗎?」「你不能用沒時效的工具嗎?去找看看，一定有」「可以用在全專案，不限於這個嗎?」。
- 新增 `tools/bridge.py`（say／listen --once）與 `tools/bridge-channel.mjs`（Claude Code channel，沒有時效）：任何專案都能傳、收電腦／雲端／Duet 的共用訊息。Stock-web 12/23 實測：電腦、雲端排程新主機、Duet 傳訊電腦都即時收到。
- core.md「電腦、雲端、Duet 互通」加傳訊用法；docs/cloud.md 加「共用訊息管道」。
- 測試：test_bridge（送出帶權杖與英文來源、沒權杖不送、channel 交握宣告 claude/channel）。

## 0.71.7（2026-12-23）

使用者：「之後自己去跟duet及雲端的clsude溝通，自動化不要再讓我費心」「我要的是我不管在哪邊交代一件事，你們全部都要能完全搞清楚前後文及狀況，並互相配合快速完成任務，不要甚麼都要透過我，全自動化」「交接紀錄也一樣…我要你們分工並了解其他claude都在幹嘛」「做甚麼事都要讓電腦、雲端、duet都知道。沒有一個被排除在外」。
- core.md 加「電腦、雲端、Duet 互通」：共用任務板 `Stock-web/docs/bridge/TASKS.md`。開工先讀，交代同一輪記進去，開工、換工作、做完、寫交接都更新自己那列；自己溝通，不叫使用者轉傳。
- 測試：test_cloud_setup test_start_replaces_self_and_reruns_once（開機腳本自我更新實跑、不連網）。12/23 雲端排程全新主機實測：設定指令碼 install 自動裝 openssh-client，ssh-keygen 在，版本 0.71.6。

## 0.71.6（2026-12-23）

使用者：「你都開始做及驗證」。12/23 雲端實測：主機自動更新到 0.71.5，但 `~/.claude/cds-cloud-setup.sh` 仍是 12/22 第一次下載的版本（沒有 need_ssh_keygen），所以仍沒有 ssh-keygen——更新只換系統本體，不換開機腳本。
- `cds-cloud-setup.sh start`：更新後用原始碼那份換掉自己，再用新版重跑一次 start。
- `usage_guard.py` 每小時自動更新前，先用已更新的原始碼（`CDS_SRC`，預設 `~/.cds-src`）換掉舊開機腳本（已經在跑的舊主機也換得到）。
- 測試：test_hooks_audit U_CloudAutoUpdate.test_refreshes_stale_script_from_source、test_cloud_setup test_start_refreshes_self。

## 0.71.5（2026-12-23）

使用者：「你怎麼又在更正了？全域優化系統到底有沒有用啊」。這場對話壓縮 3 次後，巡檢回覆寫了「只剩」「父程序是…」沒先跑 `gate.py draft`，送出後被回答檢查退回、補了兩次更正。根因：0.71.3 改成草稿提醒每場只出現一次，壓縮後那段提醒被摘要掉、不再出現。
- 壓縮或接續後（SessionStart compact_msg）重設提醒，下一則訊息再提醒一次先檢查草稿。
- 測試：test_gate Reply.test_draft_tip_only_when_screen_streams（壓縮後再提醒）、test_hooks_audit test_compact_resets_draft_tip。

## 0.71.4（2026-12-23）

Duet 12/23 08:4x 回報：掛上 secrets 後用量中繼仍失敗，因為容器沒有 `ssh-keygen`，`usage_from_relay` 直接回 False、不寫 log；用 apt 裝 openssh-client 後讀到「來源 relay：5 小時 5%、7 天 12%」。
- `cds-cloud-setup.sh`：`install` 與每次 `start`（含已裝過的主機）缺 `ssh-keygen` 就 apt 裝 openssh-client。
- `gate.py usage_from_relay`：缺 `ssh-keygen` 或 `gh` 時寫一行 log。
- 測試：test_gate UsageRelay.test_missing_ssh_keygen_logged。

## 0.71.3（2026-12-23）

使用者：「現在token耗很兇，這也要優化，要做到同時省token又達到我所有的要求」（續）。這場對話實際看到的兩處浪費：
- 【回答先檢查（hook）】原本每則使用者訊息都注入：改成每場一次，回答被退回後的下一則再提醒一次。
- 【規則已更新（hook）】原本比修改時間，每次 update 只改了「claude-dev-system:begin v0.7x」版本標記也會提醒、叫 Claude 重讀整份規則：改成比內容雜湊並忽略版本標記；內容真的改了才提醒。舊狀態存的是修改時間，型別不同時只換基準不提醒。
- 測試：test_gate Reply.test_draft_tip_only_when_screen_streams（一次＋退回再一次）、test_hooks_audit V_RulesDigest。

## 0.71.2（2026-12-23）

使用者：「現在token耗很兇，這也要優化，要做到同時省token又達到我所有的要求」。
- 實測 gate.log：回答檢查 146 次、約 5.36 美元、每次平均輸入 14,914 token；動手前確認 69 次、約 0.43 美元。
- 回答檢查的依據不再放固定格式、沒有事實內容的 hook 提醒（【回答先檢查】【背景任務巡檢】等），但照樣算進長度上限，所以涵蓋的工具呼叫和以前一樣多。最近 8 場對話實測：工具呼叫數 8/8 相同，依據字數少 5%。依據長度上限沒有再調低（2 場仍需要 14,000 字，調低要先重驗準確度）。

## 0.71.1（2026-12-23）

- 已經在跑的雲端對話也會更新：雲端（CLAUDE_CODE_REMOTE=true）每小時在背景跑一次 `cds-cloud-setup.sh start`（`CDS_CLOUD_AUTOUPDATE=0` 可關）。實測起因：雲端對話開工時是 0.65.1，之後發的 0.66～0.71 都沒更新到；使用者 12/23：「一更新或一修改任何設定等，原本的對話也能馬上更新」。測試 `test_hooks_audit.py` U_CloudAutoUpdate。

## 0.71.0（2026-12-23）

使用者：「交接紀錄都不完全有遺漏這點，也要改到全域優化系統」，並同意這場對話整理出的 6 項全部加進全域系統。
- ① 使用者說做完了或決定了（「我加好了／改了／決定／同意」）→ UserPromptSubmit 注入【記進交接（hook）】，這一輪就寫進交接紀錄（起因：使用者說網域都加上了，交接仍寫「Andy 加網域就能雲端做」）。
- ② 全域規則：給其他 Claude（雲端、Duet、agent）的提示詞先對照交接的待驗證清單與使用者剛做完的事。
- ③ 全域規則：說「電腦、雲端、Duet 都可以」前每個環境都要實測，沒測的寫「還沒測」。
- ④ 測試：`test_aaa_real_home_snapshot.py`／`test_zzz_real_home_untouched.py` 全套開頭與結尾比對真實 settings.json、CLAUDE.md、dispatch-config.json、local.json 的雜湊；手動餵事件測 hook 時設 `CDS_HOOK_TEST=1` 不把測試文字記成使用者的話。
- ⑤ 全域規則：專案規定交接一次推的，同一輪的交接修改累積到收尾一次推。
- ⑥ 全域規則：預計超過 1 分鐘的工作開始前先講，等待中定時報進度。
- 全套測試 817 個通過（跳過 3）。

## 0.70.1（2026-12-23）

- `usage_guard.py --print` 照實際來源印「已改問自己的主機／已改用 claude -p 讀到用量」（Duet 實測經主機讀到，訊息卻寫 claude -p；使用者問「剛剛的權杖duet有驗證過了嗎?」時發現）。

## 0.70.0（2026-12-23）

使用者：「你真的有實際確定全域優化系統整個更新(直接專案更新及透過exe更新都算)、修改視窗、開關設定、填入值等全部都能在原本的對話完整生效了嗎?…一更新或一修改任何設定等，原本的對話也能馬上更新並照全域優化系統嗎?」
- 這場對話（VS Code，已在跑）逐項實測：exe 的更新路徑（下載 main 壓縮檔＋視窗的套用函式）更新到 0.69.0 成功；設定視窗的用量提醒開關關→提醒消失、開→同一次工具呼叫就出現；settings.json 暫時加 hook→同一次工具呼叫生效、移除也即時；settings.json env→數秒後生效；新增 skill→數秒後叫得到；skillOverrides 關閉→馬上叫不到。測完都還原並逐位元組比對。
- 規則檔更新提醒改成工具呼叫後也檢查（原本等使用者下一則訊息）；新增【語言設定已變更（hook）】：回覆語言設定中途改了就提醒。
- 設定視窗、指令、README、CLAUDE.md 的「重開 Claude Code 對話後生效」改成實測結果；新登記的 MCP 伺服器仍要新對話（Claude Code 在對話開始時固定 MCP 清單）。

## 0.69.0（2026-12-23）

使用者：「你的檢查是不是真的有檢查到所有要檢查的地方也要加入到全域優化系統」（起因：金鑰寫進 Excel 時讀到空字串，檢查②空值對空值也算相同，回報成已記錄）。
- 全域規則加「檢查要驗得出錯」：寫入後從目的地讀回和來源逐字比對（不可為空）、拿原始來源比、說全部前逐一列出並查到、測實際會走的路。
- 回答檢查加 F 類「檢查驗不出問題」：說通過／相同／已寫入／已生效，但那個檢查本身抓不到錯，就退回。

## 0.68.0（2026-12-23）

使用者選「方法 2」（Duet 容器的 claude 回「Claude Code isn't signed in inside this container」，讀不到用量），並要到期前提醒。
- `gate.usage_from_relay()`：claude -p 讀不到用量時，改問 dispatch-config.json `usageRelay` 設定的主機（使用者自己的 Oracle 東京主機，經 Cloudflare Worker 一般網域）。用 secrets 裡的 SSH 私鑰簽「usage|秒數」，不另存密鑰；主機用 `claude setup-token` 的一年期權杖讀回應標頭的用量。usage.json 記 source=relay 與 relay_renew_by。
- 主機權杖到期前 30 天，UserPromptSubmit 每天注入一次【用量中繼權杖（hook）】。
- 測試：`test_gate.py` UsageRelay、`test_hooks_audit.py` R_RelayRenew；test_gate 的 Base 連 HOME 也換到暫存（這次寫測試時曾覆蓋本機 dispatch-config.json，已從 secrets 備份還原）。

## 0.67.0（2026-12-23）

使用者：「可以不要一直更正嗎?一開始就寫好不就好了嗎?一直更正他媽的很亂啊」「為什麼每次都要重開才會生效…能不能用成不重開原本的繼續也能生效」。
- 根因：VS Code 邊產生邊顯示的對話，回答送出後才檢查，沒通過只能再補「更正：」；要先扣住得換掉程序的啟動參數，已經在跑的對話做不到。
- 新增 `gate.py draft <檔>`：送出前用同一套回答檢查判草稿，沒通過就列出要改的地方；通過的判定以內容為鍵存起來，送出後 MessageDisplay／Stop 直接沿用，不再呼叫模型。
- 畫面扣不住的對話（held=False），每則使用者訊息由 hook 注入【回答先檢查（hook）】提醒先跑草稿檢查。只靠 hook 與工具，已經在跑的對話立刻生效，不用重開。
- 測試：`test_gate.py` Reply.test_draft_check_then_send_reuses_verdict、test_draft_tip_only_when_screen_streams。

## 0.66.1（2026-12-22）

使用者：「為什麼你傳過的字我vs code都看不到?出現一下就消失了，你是不是把全域優化系統改壞了?」
- 根因：0.63.0 讓畫面扣不住（邊產生邊顯示）的對話只補「更正：」，但 MessageDisplay 那關沒跟著改，沒通過的回答仍換成空白，使用者看到字出現又消失、連要他決定的問題都看不到。
- 修正：`gate.display` 在 held=False 時沒通過也照原文顯示，由 Stop 要一段「更正：」。測試 `test_gate.py` Reply.test_bad_reply_stays_visible_when_screen_streams。

## 0.66.0（2026-12-22）

使用者：「請想辦法讓第 4 項用量提醒在沒有 .credentials.json 的雲端也能讀到用量」（Duet 頻道主機實測：有 `claude` 2.1.355、沒有 `.credentials.json`，`usage_guard.py --print` 讀不到用量）。
- `tools/gate.py` 加 `refresh_usage()` 與子指令 `usage`：叫一次最小的 `claude -p`（haiku、只回 1），從 stream-json 的 `rate_limit_event` 記進 usage.json；不再靠回答檢查剛好有跑。電腦實測約 3.8 秒、0.00008 美元，拿到 5h／7d。
- `usage_guard.py` 讀不到用量端點時：`--print` 當場叫並印新數字；hook 在背景叫（不拖慢對話），每個 checkTtl 最多一次。關掉用量提醒（`CDS_USAGE_ALERT=0`）或設 `CDS_USAGE_CLAUDE_P=0` 就不叫。
- 回答檢查與讀用量共用同一份 `claude -p` 參數與環境（`_claude_p_args`、`_child_env`）。測試：`tests/test_hooks_audit.py` Q 組；既有用暫存家目錄跑 hook 的測試設 `CDS_USAGE_CLAUDE_P=0`，不在測試裡真的叫 claude。

## 0.65.1（2026-12-22）

- `usage_guard.py --print` 抓不到用量端點時，改顯示已存的用量與來源（雲端實測：usage.json 有 claude-p 記的 5h 59%／7d 71%，--print 卻只印「讀不到」）。門檻判斷原本就讀已存的數字，不受影響。

## 0.65.0（2026-12-22）

使用者：「但你不是說雲端讀不到用量？還是還有方法還沒試過，你再找找並嘗試？」
- 官方 Agent SDK 文件：`claude -p --output-format stream-json --verbose` 會輸出 `rate_limit_event`（`unifiedWindows.five_hour／seven_day` 的 `utilization`、`resetsAt`）。電腦實測拿到 5h 57%／7d 71%，和用量端點完全相同。
- `tools/gate.py` 回答檢查呼叫 `claude -p` 改用 stream-json，順便把用量寫進 `state/usage.json`（source=claude-p），hook 照讀；不多花錢。
- 試過不行的：把 `/usage` 當提示送給 `claude -p`（被當一般問題跑一整輪，$0.25，沒有用量）。
- 測試：rate_limit_event 寫入 usage.json、沒有事件不動、假 claude 程式要收到 stream-json 參數。

## 0.64.1（2026-12-22）

- 回答檢查漏收一個字的回覆：`split_words` 只收 2 字以上，使用者回「要」「好」「刪」被丟掉，檢查以為沒經同意（實測 2026-12-22：使用者回「要」後加規則被退回兩次）。改成 1 字以上就收，加測試。

## 0.64.0（2026-12-22）

使用者：「只寫重點，不要自己加一隊限制跟不必要的內容，我全域優化系統有提到吧?」「所以全域優化系統有這段嗎?」「要」——原本只寫在 Stock-web CLAUDE.md，全域規則 0 檔命中。

- `rules/core.md` 加「只寫重點」：回覆、交接、提示詞、派工說明都只寫必要步驟與重點，不自己加規則、限制、提醒或不必要的內容。

## 0.63.1（2026-12-22）

- 扣不住時的提示句改成「開新對話應該就能先檢查再顯示，但還沒實測」：原句寫成定論，回答檢查自己挑出「新對話還沒實測卻斷言」。

## 0.63.0（2026-12-22）

使用者：「然後你現在還是一直重複說話,這跟全域優化系統有關嗎？要不要改善？」「好，但最好還是直接有扣住」。
實查：這場對話 12/21 23:42 開，VS Code 包裝（cds-claude.exe，0.59.0）12/22 05:05 才裝、只對新對話生效；claude.exe 由 Code.exe 直接啟動、帶 `--include-partial-messages`，回答邊產生邊顯示，MessageDisplay 扣不住。回答檢查每次退回都要整則重寫，使用者就看到同樣的話好幾遍。

- `tools/gate.py`：每場對話查一次 Claude 程式（`CLAUDE_PID`）的啟動參數；帶 `--include-partial-messages`＝扣不住。
  - 扣得住（新對話、終端機）：照舊整則扣住、沒過就藏起來重寫。
  - 扣不住：退回時改成只補一段「更正：」逐句寫哪句不對、正確內容與依據，不整則重寫；第一次更正時附一句「開新對話就會先檢查再顯示」。過程說明被挑出的也一樣只要求更正。
  - 查不到參數時當作扣得住（照舊）。
- 測試：扣不住只要求更正、提示只給一次；扣得住照舊整則重寫；查不到當作扣得住；測試不讀跑測試那場對話的程序參數。

## 0.62.2（2026-12-22）

雲端驗證第二輪（選 Stock-web 開新對話）：①自動更新到 0.62.1 正常；②環境設定「存放庫」裡的 secrets 在選了專案時不會一起掛上，金鑰被略過；③狀態列：對話回應多次後 `statusline-seen.json` 仍不存在（轉接程式每次執行都會寫它）→ 雲端網頁版不執行 statusLine。
- 開工腳本讀不到 secrets 時，輸出【雲端金鑰（hook）】要 Claude 用 add_repo 掛上 secrets 再重跑 start。
- 雲端用量照實記為限制：沒有登入憑證檔、沒有 OAuth token 變數、不執行狀態列；唯一剩下的做法是把電腦的帳號登入 token 放進雲端，等於交出整個帳號，不做。雲端看不到用量提醒，電腦照常。狀態列轉接保留（無害；之後雲端若開始執行狀態列就自動生效）。

## 0.62.1（2026-12-22）

雲端最後驗證：`statusline_usage.py` 已註冊，但 usage.json 沒有數字，分不出是雲端不跑狀態列，還是有跑但沒收到 rate_limits。
- `tools/statusline_usage.py` 每次執行都寫 `state/statusline-seen.json`（時間、有沒有 rate_limits、有哪些窗）。測試補檢查這個檔。

## 0.62.0（2026-12-22）

使用者：「寫好讓雲端自動安裝全域系統的開機腳本，但要設開關，隨時能開啟或關閉整個全域優化系統，也可以各項功能單獨控制」「全域優化系統雲端也要能隨時更新，不管是改優化系統還是更新新版優化系統都要」「好，剩下三件和併主線都做完」。

- 雲端開機腳本 `installer/cloud/cds-cloud-setup.sh` 併進 main（Micro 試裝、雲端兩輪實測、雲端新對話實測通過）；說明 `docs/cloud.md`。
  - `install`：安裝＋verify＋註冊開工 hook；root 時建 `/usr/local/bin/py`（規則裡的 `py -3` 在雲端轉給 `python3`）。
  - `start`（每場開工）：有新版自動 update、套用 CDS_* 開關、有掛 secrets 就合併金鑰並照抄電腦的 `dispatch-config.json`（用量門檻與電腦相同，電腦目前 90%／97%）。
- 雲端用量：雲端沒有登入憑證（實查：沒有 .credentials.json、沒有 OAuth token 變數），原本的用量端點讀不到。新工具 `tools/statusline_usage.py` 把 Claude Code 交給狀態列的 `rate_limits`（官方狀態列文件：Pro／Max／Ultra 訂閱才有，第一次回應後出現）寫進 `state/usage.json`，hook 照讀；開機腳本在沒有狀態列設定時自動註冊。
- 雲端改本系統也能發版：`.github/workflows/auto-tag.yml` 在 main 的 `config/VERSION` 改變時自動打 tag，再用 workflow_dispatch 觸發 `release.yml`（雲端代理擋 tag：git push 與 API 建 ref 都 403，2026-12-22 實測；GITHUB_TOKEN 建的 tag 不會觸發其他 workflow）。電腦照舊推 tag 也可，已存在就略過。
- 測試 `tests/test_cloud_setup.py`：腳本從 main 下載自己、結尾 exit 0、只有 LF、bash 語法、狀態列轉接寫入後 hook 讀得到、沒有 rate_limits 不動、自動打 tag 流程。

## 0.61.1（2026-12-22）

使用者：「修盤點誤報」——Stock-web 雲端開場提醒「盤點索引之後改過 4958 個檔」，`project-scan.py --check` 實際只有 21 個（原本顯示 23，另 2 個是盤點檔自己被算成刪除）：hook 只看修改時間比索引新，雲端每次重新 clone，所有檔都算改過。

- hook 健康檢查改用 `project-scan.py` 的 `diff_index`，和 `--check` 同一套內容比對（刪除的檔、`.github` 等點開頭資料夾也一致計入）；最多跑約 2 秒，超時只報已確認的數量。
- `--check` 不再把盤點檔與索引自己算成「刪除」（Stock-web 自己的產生器會把它們列進索引）。
- 測試：重新 clone（內容不變、修改時間變新）算 0 個；改、刪、新增照算；超時不誤報刪除。

## 0.61.0（2026-12-22）

使用者：「好，實測看看」——雲端 session 實測開機腳本草稿：用改 dispatch-config.json 旗標當開關，uninstall 會留下該檔，重裝時出現「已存在且不是本工具寫的，略過」，之後 update 不再接管。

- hook 直接讀環境變數當開關（不改設定檔）：`CDS_TASKCHECK=0` 關背景任務巡檢、`CDS_SUBAGENT_BRIEF=0` 關 agent 開工補充（交報告守門照常）、`CDS_PROCCHECK=0` 關殘留程序提醒、`CDS_PROJECT_AUTO=0` 關專案自動化的自動立規矩與自動盤點（健康檢查門檻不變）。設成其他值或沒設＝照設定檔。
- 測試：預設開、設 0 關掉且不影響其他欄位、設 1 照設定檔。

## 0.60.0（2026-12-22）

使用者：「用量守門開關的範圍比預期大，這可以分開吧，你沒實際嘗試改正怎麼知道」——Micro 試裝雲端開機腳本時發現 `--usage-guard off` 會把整支 hook（8 個事件）拿掉，查證守門、專案自動化等一起停。

- 新增「用量門檻提醒」單項開關：只管要不要注入【用量守門（自動）】，其他 hook 功能照常、hook 條目不動。
  - `install.py web --usage-alert on|off`（存 local.json `usageAlert`，hook 每次讀，立即生效）。
  - 環境變數 `CDS_USAGE_ALERT=0` 優先於 local.json（雲端用環境變數開關、不改檔）。
  - 設定視窗核心區加勾選「用量門檻提醒」；匯出／匯入設定檔、全部啟用／關閉都含這項。
- `--usage-guard` 仍是整支 hook 的總開關。
- 測試：hook（預設開、只關提醒時專案健康檢查照常注入、環境變數優先）、設定視窗（關掉後 hook 照樣註冊）、指令列（hook 條目一字不動）。

## 0.59.1（2026-12-22）

使用者（AI-Search&Fetch 待辦「讀 AI Studio 額度頁」）：「AI-Search&Fetch「讀 AI Studio 額度頁」我同意了。」

- 到使用者帳號 AI Studio Rate limit 頁（免費層）核對 `keypool.QUOTAS`：gemini-4-hydrogen、3.8-flash、3.6-flash、3-flash 每天 20 次，3.5-flash-lite、3.1-flash-lite 每天 500 次，和原表相同。
- 補上 `gemini_pool` 標免費但表上沒有的兩個：gemini-2.5-flash-lite 每天 20 次、gemma-4 每天 14,400 次（原本不在表上＝測試模式每天只給 1 次）。

## 0.59.0（2026-12-22）

使用者：「你要做之前就要確認，甚麼做完之後才對照」「不是只有像這個電腦硬體及重現論文、照規格做，是全部不管甚麼事情都要」「一次就回答我要的內容，不要再那邊給自己加限制，根本就沒有這種限制」「每次我說的話在給我開始前，都要去看是不是真的都照我的原話做到的了」「不要甚麼都等我問才確認，要自己去確認，有發現不符合我原句的地方就要用到符合為止」——重現論文時說「只剩硬體和框架不同」，其實輸入前處理也不同；又說「沒辦法重跑」但沒算過時間。

- 新工具 `tools/gate.py`，兩道關卡（hook 強制，不靠自覺）：
  - **動手前確認**：使用者每說一句話就逐句記下；還有句子沒對到做法前，改檔、commit／push／發布、刪除、長時間工作都會被擋（PreToolUse）。小事 `gate.py quick --do … --files …`；多件事或照原文做用 `gate.py confirm`：使用者每一句、依據原文（論文／規格）範圍內每一句都要有一列，標「相同」要寫程式在哪一行而且那一行真的有那些字，標「准許不同」要附使用者原話；長時間工作還要附試跑輸出。新的話、清單外的檔、確認後又改設定都會讓確認作廢。最後由 Sonnet 看一次做法有沒有漏、打折、自己設限。
  - **回答檢查過才顯示**：MessageDisplay 扣住整則回答，Sonnet 對照使用者原話與這場對話的工具紀錄（含 hook 提醒），抓沒查證的定論、自己設限、漏做或打折、發現不符卻停下來等使用者、重問；「只剩」「都一樣」「沒辦法」這類全稱句由程式先點名要逐句核對。沒過就不顯示、Stop 退回重寫（最多 3 次，之後照顯示並標 ⚠）；檢查用的模型叫不到時照顯示並標「沒有經過檢查」。
  - VS Code 會先逐字顯示原文：安裝時用系統內建的 C# 編譯器做一支啟動小程式（`bin/cds-claude.exe`），設到官方設定 `claudeCode.claudeProcessWrapper`，只拿掉 `--include-partial-messages`；只動這一個鍵，移除時還原。新開的對話才生效。
- 實測（2026-12-22）：7 項驗收（前處理不同要開跑、漏一句論文、未查證說只剩硬體不同、沒算時間說沒辦法重跑、正常回答、沒查就說 VS Code 不支援、做一半說完成）加 1 項（發現不符卻停下來問）各跑多輪全部正確；拿這場對話 30 則真實回答重播，「只剩 GPU 和框架不同」「30 小時沒辦法重跑」都穩定抓到；VS Code 實測被退回的那則畫面上完全沒出現。每次檢查約 US$0.028、中位數 6.3 秒（九成 10 秒內）；以這場對話計，額外費用約為主對話的 5%（[價格](https://platform.claude.com/docs/en/about-claude/pricing)）。
- 核心規則加入使用者原話（沒有「做不到」、自動自發確認、沒查證不下定論、說過的就是決定）；刪掉「沒辦法扣住回答」的舊說法（usage_guard.py、answer-check.py）。
- 關閉：`gate.py off`（兩道都關並還原 VS Code 設定）；只關一道：local.json `"gate": {"confirm": false}` 或 `{"reply": false}`。

## 0.58.0（2026-12-22）

使用者：「影片工具抓 YouTube，你在試試看，實際查證，不要別人寫甚麼你就相信，總會有辦法解決。」——同一支探測腳本在三處各跑一次：家用網路全部正常；Oracle 東京、Modal（Azure 阿姆斯特丹）只有搜尋可用，影片資訊、字幕、下載都回「Sign in to confirm you're not a bot」。

- video.py `transcript`：YouTube 擋 IP 時自動改用 Gemini API 讀公開 YouTube 網址（由 Google 讀影片，與本機 IP 無關；不繞 bot check、不用 cookies、不換 IP）。每 30 秒一段各問一次：一次問 2 分鐘只涵蓋 75%、時間最多偏 23 秒；分 30 秒後涵蓋 97.6%、正確 97.4%（aircAruvnKk 前 2 分鐘對英文字幕逐字比對，gemini-3.5-flash-lite）。
- 每段結果存 `gemini_seg/`，額度用完或中斷後重跑只補沒做的段；最多轉 60 分鐘（自訂上限，`video.json` 的 `geminiTranscriptMaxMinutes`）。影片長度用 Data API，沒金鑰用搜尋清單。需要 `gemini` 金鑰。
- 被擋的錯誤改成 `YouTubeBlocked`（SystemExit，退出碼仍是 3），`info`／`frames`／`download` 行為不變，訊息多列不受影響的指令。
- 實測：Oracle 東京主機跑 `transcript jNQXAC9IVRw` 與 `--grep` 成功。測試 `tests/test_video_blocked.py` 4 項。

## 0.57.0（2026-12-22）

使用者：「再逐頁確認一次中文譯本有沒有問題」「並根原文比較」「要我把『逐段英中對照』和『拆字、公式缺字檢查』加進全域翻譯流程，並發布新版（含 exe）嗎？要」——v0.56.0 的程式檢查全過，逐段讀 143 段仍找到約 35 處要改（含譯錯 3 類）。

- doctrans layout：產生 `layout/review.md`（依閱讀順序的逐段英中對照，只列還沒核對的）；沒核對完時結果會印警告與段數，讀完用 `layout --reviewed` 標記，之後改過的段落會重新列出。
- 新檢查：英文單字被拆成兩行（「I／mageNet」）；行內公式與引用編號比原文少（比次數，實測抓到 F(x, {W}) 掉逗號 2 處，只比有無會漏）。
- 翻譯提示詞加一條：否定、程度與推測語氣照原文，不加重也不減輕。
- skill papers.md 加「逐段核對要看什麼」。測試 `LayoutReview`。

## 0.56.0（2026-12-22）

使用者：「而且我發現你排版用的跟原本的完全部一樣，太多地方都變了，要改的跟原本近乎一樣。」——論文譯本原本是抽出內容重新排版（12 頁變 15 頁、雙欄變單欄、圖表換位置）。

- 新指令 `doctrans.py layout`（`doctrans_lib/layout.py`）：在原 PDF 上換文字，頁數、分欄、圖表、公式都在原位。版面用 BabelDOC 0.8.2（AGPL-3.0，`layout --install` 裝在獨立環境、以獨立程序執行，不隨本系統散布）；譯文由本機伺服器供應，沿用 Gemini 金鑰池、術語與逐段檢查。
- 圖表短標籤（含直排軸名）在原位以同字級替換；刪引用後殘留的英文逗號與 LaTeX 畫線底線的殘跡；每頁逐字比對，除了指定要換的字其他不能少（實測抓到圖 6、圖 7 圖說被誤刪二十幾個字並修正）。
- 實測 He et al. 2016：12 頁、頁面尺寸與原文相同，正文小數全在（million／billion 換算成萬／億除外）。skill papers.md 改成論文預設用 layout。測試 `KeepLayout`。

## 0.55.2（2026-12-21）

使用者：「你有一樣弄成要用到才讀嗎?避免不用時額外浪費」「好，拆開並發布 v0.55.2，exe也要，然後我還發現現在視窗的功能總攬字會被截掉，這個也改。」

- skill cds-doc-translate 拆成三檔：`SKILL.md` 只留共用流程（7,078 → 2,634 字），學術論文經驗移到 `papers.md`、各廠牌規格書格式移到 `datasheets.md`，依文件類型只讀符合的那份。逐行比對：原 59 行全部保留。
- 設定視窗「功能總覽」內容欄每行右邊被截：換行寬度把「類型」欄寫死 120px，150% 縮放時實際 164px，也沒扣標籤內距 → 22 列有 20 列被截。改成量兩欄實際寬度再算（`gm.whats_new_wrap`），視窗加最小尺寸 700×400。實測 1100／760／1500 寬都是 0 列被截。測試 `test_wrap_never_wider_than_content_column`。

## 0.55.1（2026-12-21）

使用者：「把表格第一欄對齊的問題也修好」——doctrans 排版逐格決定置中（14 字以內置中），同一欄短的置中、長的靠左（He et al. 2016 表 6 第一欄「ResNet-20」置中、「Highway [42, 43]」靠左）。

- makepdf：改成整欄一起決定（`center_columns`）：該欄每一格都在 14 字以內才整欄置中，否則整欄靠左；分組列不參與。測試 `TableAlign`。

## 0.55.0（2026-12-21）

使用者：「然後你也幫我把原論文下載下來，並用全域優化系統的工具翻譯成中文版，原文與中文都要留。」「做完後可以反覆優化，並把這次經驗也加到全域優化系統，及發布新版本，exe也要。」——用 doctrans 翻 He et al. 2016（arXiv:1512.03385，CVPR 雙欄 12 頁），第一次翻學術論文，實際踩到的問題逐一修掉。

- doctrans 支援學術論文：`init` 看到「Abstract」＋「References」就寫 `doc_type: "paper"`；正文與圖標籤改用論文版提示詞（學術譯者、殘差／捷徑連接／錯誤率／資料集等術語、引用編號照原文、原文沒有的參考文獻清單不可自行補上；圖的座標軸與圖例要翻）。實測規格書版提示詞：error 譯成「誤差」31 次、「錯誤率」25 次、出現「數據集」；第一版論文提示詞讓 Gemini 在三段內文後憑記憶附上參考文獻。
- 新模組 `doctrans_lib/columns.py`：雙欄論文改依欄位順序擷取原文（markitdown 會左右欄逐行交錯、吃掉空格）；雙欄規格書（ADI ADXL345 實測判定雙欄）仍用 markitdown 保留表格。粗體短標題自成一段（表格裡加粗的最佳數字不算），連字 ﬁ→fi。
- 首頁標題：跳過直排文字（arXiv 浮水印）；論文標題（4 字以上、首字無數字）不再被拆成「型號＋副標」或換成圖裡的「CIFAR-10」。`pdf_meta` 用完關閉 PDF（Windows 上檔案一直被占用）。
- 圖：直排軸名也翻並照原方向放回；刻度數字不和軸名併成一個標籤（「30 iter. (1e4)」）；輸出圖片時緊貼圖說的那一邊不多留邊界（圖 6 切到半行圖說）。
- skill cds-doc-translate 加「學術論文」一節。測試 `TwoColumnPaper`、`PaperMode`（共 40 個 doctrans 測試）。

## 0.54.4（2026-12-15）

Stock-web 一整天 vitest 間歇性整批失敗（「Cannot read properties of undefined (reading 'config')」，失敗的檔與數量每次不同，連單獨跑也會失敗）。查到 vitest 官方 issue #10812／#11011：Windows 上工作目錄的磁碟代號是小寫（`c:\`）時 `@vitest/runner` 被載成兩份，一定失敗；大寫（`C:\`）一定通過。本機實測同兩個測試檔：`c:` 2 failed、`C:` 2 passed。Claude Code 重設工作目錄用的是小寫。

- resgate `run`：子程序工作目錄先轉成系統標準寫法（`canonical_cwd`，Windows 用 `os.path.realpath`，磁碟代號大寫）。測試 `test_resgate_cwd.py`。

## 0.54.3（2026-12-15）

Stock-web 使用者：「claude-dev-system的部分你也直接改好。」——全域 `project-scan.py --check` 在 Stock-web 誤報「改過 2,163 個檔」，專案自己的 `scripts/ops/projectScan.ts --check` 只有 2 個：兩支共用 `.claude/project-scan.json`，專案版雜湊前把 CRLF 統一成 LF（Windows 本機與雲端簽出一致），全域版用原始位元組。

- project-scan：檔案雜湊改成 CRLF 先統一成 LF（`content_sha256`；單獨的 CR 不動）。舊索引第一次 --check 會因雜湊算法不同把含 CRLF 的檔算成改過，重跑一次盤點即恢復。測試 `HashIgnoresLineEndings`。

## 0.54.2（2026-12-09）

使用者：「完全逾時、沒有回應的呼叫，用量記不到。TDX 只記到換取 token 的那一次…這兩個能解決嗎?」「Gemini 每個專案每天的額度數字是之前記錄的…這個算長期問題嗎?」

- 規則 2d 第 4 條補兩點：測試用量「送出就算」（成功、429、5xx、逾時都算，與本系統 gemini_pool／websearch／video 在送出前記一致；先換 token 的服務，用 token 的請求算在原金鑰上）；額度數字會過期是長期問題（Gemini 一般模型的免費額度官方只在 AI Studio 帳號頁顯示，`QUOTAS` 靠撞到 429 時的 `quotaValue` 自動校正）。
- AI-Search-Fetch 已照做（逾時記狀態 0、TDX 學 token；正式站實測逾時有記到）。

## 0.54.1（2026-12-09）

使用者：「3.5 Flash → 3.7 → 3.6 → 3.8，這樣排怎麼感覺是倒過來的?」「全域系統你有補上各種用途要用適合的模型，然後同類型能力好的優先，全不金鑰沒了再用次等的了嗎?」

- `model_quality`：文字分數改為 `text_factuality`（事實正確性）與 `text`（整體品質）兩榜平均。2026-11-22 排行榜：事實正確性 3.5 Flash 1478 > 3.7 1476 > 3.6 1472 > 3.8 1469（只差 9 分、信賴區間大多重疊），整體品質 3.8 1501 > 3.7 1489 > 3.5 1483 > 3.6 1479（3.8 明確領先）；平均後 hydrogen → 3.8 → 3.7 → 3.5 → 3.6。
- Gemini API 上的 Gemma 固定為最後備援，不照分數往前排：實測 gemma-4-31b-it 分數與 3.5 Flash-Lite 幾乎一樣（1444 vs 1442），但一次 46 秒、把推理過程寫進輸出、沒照 JSON 格式回。
- 規則 2a 寫明白話：「這個模型的每一把金鑰都用完才換次一等的模型，以此類推」；新模型先實測速度與格式再信分數。
- 測試：`test_model_quality` 加兩榜平均（用真實分數重現 3.8 → 3.7 → 3.5 → 3.6）、Gemma 最後備援。

## 0.54.0（2026-12-09）

使用者（在 AI-Search-Fetch 的對話）：「各項功能都要用適合的模型，然後優先使用該類型模型的最高等，全部金鑰都沒了再換次等，以此類推」「測試本機加正式站最多只能占用個模型額度的20%」「不同家的每個模型你也要去看哪個回答品質最好、最精準，全部一起比較」「還沒做的也做，全域系統也要補」。

- 新工具 `tools/model_quality.py`：跨廠商模型品質分數。資料是 LMArena 排行榜（HF 資料集 `lmarena-ai/leaderboard-dataset`，CC-BY-4.0、不用金鑰），以 `text_factuality`（事實正確性）為準、只有 `text` 分數的模型用分差中位數換算、看圖用 `vision`（缺的用文字分數換算）；取信賴區間下緣、同模型多個思考等級取最高；排行榜還沒列的新模型留在原本順序裡下一個有分數模型的前面。快取一天；某個子集抓不到就沿用上次的；HF 篩選 API 偶爾逾時，每頁重試一次。
- `gemini_pool`：同一用途內改照事實正確性排（bulk 仍 lite 家族在前）；抓不到排行榜退回價格排序。2026-12-09 的排行榜顯示價格排序會錯：3.5 Flash（1475）比 3.8 Flash（1466）準。另加「30 天內停用的排最後」（舊預覽版常比較貴，只看價格會先用快停用的）。
- `keypool`：`QUOTAS` 補 groq（每天 1K，console.groq.com/docs/rate-limits）、serpapi（每月 250，serpapi.com/pricing）、openrouter（每天 50）；`TestBudget` 加以指紋操作的 `spend_fp`、`used_fp`、`blocked_all`，部署到雲端的專案（只拿得到金鑰指紋）也能記進同一本測試帳。
- 規則 `web-sources.md` 2d：新增 2a「依用途選模型、各家一起比」（功能分類型、同類型照事實正確性、Gemini 品質工作用思考等級 high 並加輸出預留量、競速至少等 15 秒）；第 4 條補「專案的測試也算，本機與正式站合計 20%」的做法（測試請求帶擋單、服務端回報指紋、腳本記帳）。`core.md` 觸發句同步。
- 實測：同一份假資料，Python 版與 AI-Search-Fetch 的 TypeScript 版（`src/router/modelQuality.ts`）算出的分數與排序逐項相同；AI-Search-Fetch 正式站已照這套規則上線。
- 測試：`tests/test_model_quality.py` 11 項（名稱對照、校準、看圖換算、沒分數模型的位置、分頁重試與沿用、gemini_pool 品質排序、測試不連網、30 天內停用、指紋記帳與 groq／serpapi 額度）。

## 0.53.0（2026-12-09）

使用者：「我想要把這個專案看懂圖與處理圖片等圖片相關的技能及經驗加到……全域優化系統專案裡，讓之後任何電腦安裝該專案的exe都能夠運用這看懂圖與如何處理圖片的技能與經驗，但不是指包含進貨檢驗整理這部分，而是通用的任何圖片都可以」；確認「skill 名稱用 cds-image」可以、進貨單 SOP「不用動」、「Pillow 等套件併進「開發工具」勾選項」可以、「Word、PowerPoint 的檢查指令要不要一起加？要」。

- 新 skill `cds-image`：從照片瑕疵標註報告（2026-11～12，同類錯誤曾來回十幾輪）整理出的通用做法，不含任何領域內容——看懂圖（不目測縮圖座標、正方形網格、驗證圖、EXIF 轉正、小字旋轉、先拼版掃一輪並把對照存檔、分正常與異常、判斷猶豫一次就請使用者指認、先比 MD5 再懷疑自己）、標註（box／view／focus 三種座標、畫框檢查清單、先縮圖再畫線、拼圖）、放進 Office 並檢查、照片改名前備份。
- 新工具 `tools/imgkit.py`：`info`、`sheet`、`grid`（原圖絕對像素網格）、`crop`（驗證圖，可讀 annotate 規格）、`annotate`（JSON 規格產加框廣角＋特寫，多張拼一張）、`compress`、`images`（xlsx／docx／pptx 內嵌圖片的位置、超出儲存格／版面／投影片、置中、MD5 比對本地圖；有問題結束碼 1）、`render`（Windows：Excel 範圍用 CopyPicture、Word 轉 PDF 再轉頁面圖、PowerPoint 匯出投影片）。docx／pptx 直接解析 zip，不需要 python-docx。
- 實測：用這次報告的同一組座標，`annotate` 產出的 14 張圖與原本手寫腳本逐像素相同；`xlsx-images` 對到報告裡 14 張圖的儲存格與 MD5；用 Word／PowerPoint 實際建檔，刻意放大或移出範圍的圖都被抓到，`render` 三種都匯出成功。踩到並修正：Office COM 用相對路徑匯出會失敗（改成絕對路徑）。
- 開發工具（`config/devtools.json`）加 `pillow`、`openpyxl`、`pywin32; sys_platform == 'win32'`；verify 新增 `platformImports`，pywin32 只在 Windows 檢查。已啟用開發工具的機器下次 `update` 會自動補裝（每次 update 都用完整清單重跑 pip）。
- 獨立驗證（另派 agent 實跑每個指令，含透明 PNG、CMYK、灰階、細長圖、中文檔名、三種 Office 檔）抓到並修正：sheet／crop 標籤的中文檔名變方塊（字型清單沒有中文字型，改成先找微軟正黑體／Noto Sans TC／蘋方／Noto CJK）；xlsx 用絕對座標放的圖被靜默略過、跨儲存格的圖用圖檔原始尺寸判斷是否超出（改成列出並提醒、改用起訖儲存格換算）；Excel 匯出只有文字的範圍被誤判成空白（改成 3 色以下才算，重試 5→3 次）；座標超出圖片、規格缺欄位、檔案不存在、頁碼格式錯、Office 執行失敗都改成一行中文訊息（原本是 Python 例外）；compress 輸出到原資料夾會覆蓋原檔（改加 _c）；grid 範圍超出圖片時往內移並提醒；透明 PNG 改貼白底；錯誤訊息導向檔案時改 UTF-8。SKILL.md 補上 JSON 佔位符說明、預設輸出位置、置中檢查只有 Excel。
- 測試：`tests/test_imgkit.py` 24 項（留白公式、線寬下限、往框內畫、正方形網格、儲存格置中、拼圖尺寸、EXIF、框超出 view 要報錯、docx／pptx／xlsx 超出判斷與 MD5、跨儲存格與絕對座標的圖、中文字型優先、透明貼白底、文字範圍不算空白、不覆蓋原檔、中文錯誤訊息、grid 往內移、pywin32 只在 Windows 檢查）。

## 0.52.0（2026-12-08）

使用者：「上下滾動還是怪怪的，就不能用得像網頁一樣順暢嗎?」（0.49.0 已改過一次捲動）

- 根因（實測）：整頁放在同一個大框架，Tk 每捲一次要移動框架裡全部元件，耗時跟總元件數成正比（ttk 50／400／1600 個：4.9／12.6／50.7 ms）；這台設定頁 396 個元件，捲一幀 37 ms。0.49.0 每格瞬間跳 60px，每跳都卡這 37 ms。
- 版面：`SectionStack`——每區的白底、細框、標題改畫在畫布上，內容分段，每段各自是畫布項目；完全捲出畫面的段落被畫布隱藏、不參與移動（1600 個分 40 塊 5.3 ms；只在同一框架裡巢狀分組仍 23.7 ms，所以要分段）。金鑰區（216 個元件、高 2047px）每種金鑰一段，各段欄寬用 `align_columns` 對齊。說明文字換行寬改用相對位置計算（捲出畫面的段落螢幕座標不可靠）。
- 捲動：`SmoothScroll`——滾輪只加目標距離，動畫每幀走剩餘距離的一部分（先快後慢），途中再滾就加長目標、反方向立刻轉向（照 Chromium 做法：issues.chromium.org/issues/40455155）；每幀比例依實際經過時間換算，慢電腦動畫時間不變。功能總覽視窗共用。
- 實測（這台、背景工作結束後）：捲一幀 37→約 17 ms（各位置 12～26 ms，剩下的是 Tk 重畫畫面上看得到的元件，Tk 沒有搬移已畫好畫面的功能）；滾 3 格動畫 17 幀、312 ms、約 52fps。頂端、金鑰區、底部截圖外觀與原本相同、金鑰欄位對齊。
- 測試：`tests/test_gui_scroll.py` 6 項（一格剛好 60px 且先快後慢、慢電腦時間相近、途中再滾加長、反方向、到頂停止、觸控板小幅度）；寫測試時抓到每次捲動最後少 1px（零頭被丟掉），已修。

## 0.51.0（2026-12-08）

使用者：「可以把每一版改了甚麼都加在視窗上，用成點開一個按鈕後顯示出來嗎?」，接著更正：「更正，不用每一版，用長像你剛剛那樣整理的那種內容就好」「一樣版本、類型、內容就好」。

- 設定視窗頂端新增「功能總覽」按鈕：開一個次視窗，顯示「版本／類型／內容」三欄表（新到舊、相近版本合併成一列，0.1.0 到現在共 16 列），標題列顯示已安裝版本。內容欄依視窗寬度換行（Tk 只在空白斷行，中文夾英文時改用不斷行空白，否則整串中文被擠到下一行）；滾輪在次視窗自己捲、每格 60px，不會捲到後面的設定頁。
- 內容來源 `docs/whats-new.md`（人工整理的白話摘要，不是自動從 CHANGELOG 擷取）；`docs/` 本來就打包進 exe、「檢查更新」也會下載到 app/，視窗讀目前來源那份。
- repo CLAUDE.md 加一條：每次改 VERSION 都要在 whats-new.md 最上面加一列並更新標題版本。
- 測試：`test_gui_model.WhatsNew` 4 項（只讀第一張表、檔案不存在、標題與第一列版本要等於 config/VERSION、exe 與 app/ 都帶 docs/）；設定視窗實際開啟按「功能總覽」截圖、捲到底檢查。

## 0.50.0（2026-12-08）

使用者：「把金鑰和操作電腦那兩條縮短，然後你再看看現在的各項功能說明或規則能不能在需要用的的時候再讀，像搜尋工具那樣，不影響功能的同時又能省token」。

- core.md 只留觸發句、細節需要時才讀：金鑰（→ web-sources.md 2d）、操作電腦（→ 第 10 節）、教使用者操作（→ web-quick.md D 段）、影片（→ C 段）、背景任務巡檢（hook 提醒帶完整做法）、重型工作（→ core-detail.md）、讀 PDF 縮成一句；上網查資料幾乎每次查證都用，只壓縮措辭、保留指令與格式要點（整段搬走反而每次要多讀一大段）。core.md 3,504→2,715 字。
- Windows 段改成一句觸發（寫／跑 `.ps1`、從 Bash 啟動 pwsh、中文亂碼時讀新檔 `rules/windows.md`），589→182 字。
- 精簡前全文逐字存進 `core-archive.md`；`progress-diff.py` 比對舊 core.md 67 句、Windows 段 7 句全部找得到。web-quick.md 的送出前檢查指令更新成 `--excerpt`（原本只在 core.md 寫）；web-sources.md 第 10 節補「使用者正在用電腦時」一點。
- 實測（2026-12-08，`claude --safe-mode --append-system-prompt <全域 CLAUDE.md> -p "只回 OK"` 與不加的那場相減）：全域 CLAUDE.md 3,613→2,603 token（每次請求少 1,010，約 28%）；對照 0.32.0 core.md 4,762、0.38.0 core.md 2,445。
- 測試：`test_core_windows` 改成檢查全域規則指向 windows.md、windows.md 有完整規則。

## 0.49.0（2026-12-08）

使用者：「現在視窗上下滾動的時候會有點延遲，看起來怪怪的，這個要改掉，還有整體視窗現在看起來很陽春，字體也很擠又不好看，整體改良優化用好」「字體換別的看看，現在感覺太細了不清楚」「全域優化系統我想再新增說讓每個專案或是該本機全域每次使用這些金鑰時，都能照著前面我說的金鑰規則來走，能用全部每一把金鑰，也知道怎麼輪替，然後新增一個規則是若要測試的話，最多只能用總用量的20%，避免影響到真正要使用的時候」（20% 經確認指外部金鑰額度）。

- 設定視窗捲動：原本每格滾輪跳 1/10 視窗高、觸控板小幅度被 `int(delta/120)` 取整成 0、事件逐一重畫 → 累積滾動量、每個空檔只捲一次、以像素捲動（每格 60px）。
- 設定視窗外觀：改 clam 主題＋統一配色（淺灰頁面、白色區塊、藍色「套用」主按鈕、平面按鈕、白底輸入框與下拉、自繪藍底白勾的勾選框——clam 原生打勾是「✕」）；字型依序取第一個有裝的 Noto Sans TC Medium → Noto Sans TC → 微軟正黑體 UI（實測這台 Tk 沒有「Microsoft JhengHei」，寫死會被換成細字型）；金鑰區塊底部長說明改自動換行。
- 規則：core.md 加「金鑰（本機與各專案通用）」一條；web-sources.md 新增 2d（順序、Gemini、各專案怎麼拿全部金鑰——Python import keypool／gemini_pool，其他語言或雲端部署放多把環境變數自己輪替並寫測試）。
- 測試額度 20%：`CDS_KEY_TEST=1` 時 gemini_pool／websearch／video 依 `keypool.TestBudget` 記每服務每把金鑰（Gemini 每模型）本期用量，超過額度 20% 就換下一把；額度表 `keypool.QUOTAS`（附來源），Gemini 從 429 的 `quotaValue` 學真實上限；不知道額度的每天 1 次。`py -3 tools/keypool.py status` 看把數、冷卻、測試用量。
- 測試：`test_keypool.TestBudget20` 4 項；設定視窗實際開啟截圖檢查。

## 0.48.1（2026-12-08）

使用者：「新增金鑰好像沒辦法田是哪個帳號註冊的」——0.48.0 的帳號備註仍是每個名稱一格，多把金鑰時無法分別記。

- 帳號備註改成每把金鑰一格（設定視窗在該把金鑰那一列右邊），與金鑰同順序；刪掉某把金鑰時備註一起刪。`local.json` 的 `keyNotes[名稱]` 一則存字串（相容舊版），多則存清單；匯出／匯入設定檔同格式。
- 測試：`test_gui_model.test_per_key_account_notes`；設定視窗實際按「＋ 再加一把」，新列有自己的備註欄。

## 0.48.0（2026-12-08）

使用者：「我想要把視窗設定的各金鑰可以填不只一個，可以自行決定各個金鑰要不要新增或刪減，然後當有免金鑰可用還是優先使用，再換金鑰版，金鑰版也不能用再看看有沒有其他相同的但不同金鑰可用，直到都沒有才用其他替代金鑰」「我想要gemini都優先使用適合使用且免費版能用的最高等模型，若額度用完不能用就直接換試下一把金鑰，直到每把金鑰的最高等模型都用完再用下一等模型，以此類推」「各家模型可能隨時都會更新，所以要用成會去看當下的實際狀況，不然可能會遇到有新模型可用但沒用到，或是舊模型已經不能用但還一直呼叫的情況」。

- 金鑰可存多把：`local.json` 的 `keys[名稱]` 可以是清單（一把仍存字串，與舊版相容）。設定視窗每把一列（顯示／測試／刪除），有「＋ 再加一把」；終端機 `web --key 名稱=A --key 名稱=B`（同名多次＝多把）、`--add-key`、`--del-key 名稱=序號`。匯出／匯入設定檔支援清單。
- websearch：同一家依序試免金鑰 → `-key` → `-key2`…，全部不能用才換下一家；金鑰版出錯（例如失效 401）也接著試同家下一把。MCP 只帶第一把（每多一個伺服器每次請求多讀一份說明），其餘只寫進 `websearch-servers.json`。
- 新增 `tools/gemini_pool.py`（doctrans、video ask 共用）：順序為「模型高→低 × 金鑰 1→N」。模型不寫死：每把金鑰 `GET /v1beta/models`（快取 6 小時）看能用哪些與上下文上限；官方價格頁（快取 7 天，看到新模型提早重抓）判斷免費層能不能用與等級（付費輸出單價越高越高等）；停用頁停用日已過的不用。價格頁沒列的比照同家族、新一代排最前先試。429 當日額度 → 這把金鑰的這個模型冷卻到太平洋時間午夜（存 `state/keypool.json`，只存金鑰指紋）；每分鐘上限 → 等 retryDelay；limit 0 → 7 天；金鑰無效 → 整把 1 天；503 → 重試一次後換模型。`gemini_pool.py status／refresh／reset`。
- doctrans：拿掉寫死的 `DEFAULT_MODELS`，改「用途 → 排序方式」（整理／表格／審稿 best、圖中標籤 bulk＝Flash-Lite 先）；`doctrans.json` 的 `models` 仍可手動指定。video：`geminiModel` 預設 `auto`、本機檔案換金鑰時重傳；`youtube` 金鑰配額用完換下一把。
- 查到的限制（寫進說明與視窗）：官方「Rate limits are applied per project, not per API key」（aistudio.google.com/docs/rate-limits，2026-12-08 查）——同一專案的多把金鑰共用額度，要不同專案才有用。
- 實測（2026-12-08，本機 1 把金鑰）：排序為 gemini-4-hydrogen → 3.8 Flash → 3.7 Flash（價格頁未列，比照）→ 3.6 Flash → 3.5 Flash（比照）→ 3 Flash Preview → 3.5 Flash-Lite → 3.1 Flash-Lite → 2.5 Flash-Lite → Gemma 4 31B → 26B；排除免費層不能用的 4 Carbon／Neon／Argon、3.1 Pro，與已停用改轉送的 2.5 Flash。gemini_pool、doctrans `ask`、`video.py ask` 各實際呼叫一次成功；設定視窗實際加一把、輸入、刪除，狀態與「將變更」正確。
- 測試：新增 `tests/test_keypool.py` 33 項（兩邊 key_list 一致、太平洋時間午夜含夏令切換、價格頁／停用頁解析、排序、429 分類、輪替順序與冷卻、websearch 多把）、`test_gui_model` 2 項。

## 0.47.1（2026-12-08）

使用者：「內建搜尋工具的額度都用完了，真的都用完了嗎?免金鑰跟金鑰都是?」——實測沒用完：查「Gemini API rate limits」時 exa、tavily 免金鑰與金鑰版都正常回傳結果，但結果內文滿是「rate limit」，被 `LIMIT_TEXT` 當成限流，6 個來源全部誤判、整串失敗。

- websearch：成功回應（沒有 isError）只認額度專用字樣（`*_cap_reached`、quota exceeded、credits exhausted、payment required 等）；「rate limit／too many requests」這類一般字樣只在回應很短（≤600 字，像錯誤訊息）或伺服器標 isError 時才算限流（`looks_limited`）。測試 `test_rate_limit_word_in_long_result_is_not_limit`。

## 0.47.0（2026-12-07）

使用者：「也幫我支援 onsemi、Microchip 舊 Atmel 的規格書格式」「一樣要下載的你自己用，不用問我」——實測 onsemi NCP1117、LM358（onsemi.com）與 Microchip（原 Atmel）ATtiny25/45/85、AT24C256C（microchip.com）。

- onsemi：沒有書籤、章也沒編號，文字偵測曾把頁尾「8 Your Opinion Matters」、圖裡標籤「4 CRf R1 R2 …」、封裝附註「5 Dimension E …」排成假章。頁尾「www.onsemi.com Share Feedback」「N Your Opinion Matters」加進頁首頁尾規則；沒書籤時文字偵測到的章要在 PDF 上是粗體或大字才算（`figures.confirm_chapters`），不足 3 章就整份依大小切段；沒有有編號的章時圖不找小節（封面「1.0 A Low-Dropout」曾讓 32 張圖都歸到小節 1.0）。
- onsemi 圖：圖與圖說之間常夾一段說明文字，圖曾只剩細條（NCP1117 圖 30、31，LM358 圖 8、11、16）→ 不到 30pt 時跳過緊貼圖說的連續說明文字重試，遇到圖說／標題／表格／頁首頁尾就停；首頁三張並排靠得近，並排改為「同一列、水平不重疊」（圖 1、2 曾合成一張）；同一列兩個圖說併成一個區塊時用拆開後的範圍當邊界（圖 31 曾包到圖 29）；局部雙欄（左欄內文、右欄曲線圖）只取圖說那一欄；寬度判斷改用整個圖說區塊（NXP「Fig 7.」、Atmel「Figure 6-2.」編號與標題分開，只取編號時被誤判成窄欄）。
- 型號：首頁同字級時取最先出現的（曾抓成 NCV1117、NCV2904，也修正 STM32 抓成 STM32F103xB）；「NCP1117, NCP1117I,」型號清單取第一個；副標不收型號清單行。每頁都有但不到 12 字的短行不當頁首（onsemi「out」「(Pb−Free)」、KSZ8863 的「Reserved」原本會被當頁首濾掉，可能讓表格掉格）。
- Atmel：章靠書籤（`1. Pin Configurations`）、圖說「Figure 4-1.」原本就支援；頁尾「ATtiny25/45/85 [DATASHEET] 21」頁碼每頁不同（目錄頁是羅馬數字）、重複次數抓不到，加進規則；暫存器圖畫成格子，緊貼圖說 25pt 內的「表格」視為圖本身（圖 4-2 曾只剩細條）。
- 譯文有 `[[FIG …]]` 但原書找不到對應圖（Gemini 替沒圖說的方塊圖自編「[[FIG 3-1]]」、封裝圖寫「[[FIG]]」，AT24C256C 實測 5 個）：排版時移除並列出「譯文有標記但原書找不到的圖」，提示可設 `fig_uncaptioned: true` 重跑 figures（實測可補回方塊圖與 4 張封裝圖）；沒圖說的圖若上方標題是表名就是表格，不算圖。
- 回歸（v0.46.0 對新版逐張比對 14 份）：KSZ8863、LM317、TPS54331、STM32F103、LD1117、PCA9685、TLE4964、RL78/I1D、AT24C256C、ATtiny85（除圖 4-2 修正）的圖範圍與小節完全相同；ADXL345 圖 1 左緣內縮 10pt（看過沒切到圖）；其餘差異都是上述修正；KSZ8863 分段數不變（只多保留了「Reserved」）。端到端（Flash-Lite 翻譯＋圖中文化＋排版）：NCP1117、AT24C256C 表格儲存格遺失 0、未放入的圖無、無殘留標記。
- 測試 `Vendors4` 6 項。

## 0.46.0（2026-12-07）

使用者：「也幫我支援 Infineon、Renesas 的規格書格式，文件你一樣直接下載就好不用問我」——實測 Infineon TLE4964-2K（infineon.com）、Renesas RL78/I1D（ampheo 鏡像）、Renesas（原 Intersil）ISL29125（sparkfun.com）。

- 沒有圖說的圖（Renesas MCU 的時序圖、連接圖只在上方印一行粗體標題）：`init` 在圖說數 < 頁數/10 時設 `fig_uncaptioned`；`figures.uncaptioned` 找向量繪圖群（扣掉 find_tables 表格、漏抓的格線表、頁首頁尾），以正上方標題命名、編號 `P36-1`；`run` 翻譯前先 `scan`，`Doc.source_lines` 把 `[[FIG P36-1]]` 併在原文標題行後（比對只看英數字、表格裡的標題放到表格後），提示詞要 Gemini 原樣保留；圖上只印標題不印編號。RL78 53 張中 47 張對到標題、Gemini 保留 46 個，其餘依小節補放。
- Infineon：圖說「Figure 2」與標題分兩行、沒有標點；頁尾「Data Sheet 7 Revision 1.2, 日期」；每頁頁首印章名（只出現在該章的頁），`detect_noise` 改為比對有編號的章名、「型號 章號. 章名」（Renesas）出現 2 次以上即算頁首；書籤「List of tables／figures」不當章。Gemini 照抄黏在一起的「Figure2」寫成 `[[Figure2]]`，排版前統一成 `[[FIG 2]]`（TLE4964 曾有 20 個標記原樣印在頁面上）。
- Renesas：圖號「Figure 1 - 1」、文件編號「R01DS0244EJ0241」、頁尾「Rev. 2.41 Page 36 of 103」、版權「© 2024 Renesas Electronics Corporation」（帶 © 的優先）。Intersil：沒有書籤也沒有章號，編號清單（封裝附註 1～6）不再被當成章（章距平均不到 8 行就不算）；文件編號「FN8424.2」、版權「Copyright Intersil Americas LLC 2013, 2014」；同一列兩個圖說在同一文字區塊時拆開（圖 2 曾被漏掉）。
- markitdown 把頁首頁尾併成表格列（各廠牌都有）：`is_noise` 只看有字的格；濾掉後的孤立 `| --- |` 分隔列一起拿掉；只剩空行的尾段不另成一段。
- 小節／章標題要粗體或比內文大（Infineon 圖裡「1.32 Pin 1」、Renesas 表格「2.0 Mbps」曾被當成小節，圖 12 也因此被截斷）；init 沒偵測到有編號的章時不認章號（Intersil 頁尾頁碼曾被當成章）。這也修正了舊樣本原本錯的小節：STM32F103 20 張、PCA9685 8 張、TPS54331 4 張、LM317 1 張、ADXL345 1 張。
- 圖說判斷：號碼後沒標點時必須換行接標題——KSZ 左右對齊內文「Figure 8-1  shows」、ADI 單獨一行的交互參照「Figure 5」都不是圖說。並排的圖：同一列 2～3 個圖說依中心切欄，比一欄還寬的繪圖／點陣圖／外框裁到欄寬（小的向量標籤不裁，NXP 圖 2 的腳位會超過欄中線）；表格（3 列 2 欄以上）與頁首頁尾（不分欄）都是邊界（NXP 圖 13～15 曾包進上方表格、ST 圖 12 曾包到頁尾商標）；局部雙欄時另一欄、不到半頁寬的段落不當邊界（Intersil 圖 13 曾只剩細條）。補回舊版漏掉的並排圖：STM32 圖 13、PCA9685 圖 3、14、15，並把原本合成一張的 ST 圖 12／13、NXP 圖 2／3、28／29 拆開。
- 回歸（新舊版逐張比對 7 份舊樣本）：KSZ8863、LM317、TPS54331、LD1117、ADXL345 圖範圍逐一相同，KSZ8863 分段數不變、被多濾掉的只有頁首頁尾表格列；其餘差異都是上述修正。端到端（Flash-Lite 翻譯＋圖中文化＋排版）：TLE4964、RL78/I1D 表格儲存格遺失 0、未放入的圖無、無殘留標記。已知限制：Intersil 圖 13（局部雙欄）會多包到右欄一段文字；NXP 三張並排的圖 13 會帶到圖 14 左緣。
- 測試 `Vendors3` 7 項；舊測試的假資料補上章與章之間的內文（真實規格書的章不會緊貼）。

## 0.45.0（2026-12-07）

使用者：「也幫我支援 ADI、NXP 的規格書格式」——ADI、NXP 官網擋自動下載，改用使用者同意的鏡像站副本 ADI ADXL345（sparkfun.com）、NXP PCA9685（adafruit.com）實測。

- 分章優先用 PDF 書籤第一層（`common.outline_heads`）：ADI 的章沒有編號（「SPECIFICATIONS」），文字偵測抓不到；七份實測都有書籤，還補回 TI 雙欄封面的第 1、3 章與 LD1117 只出現在目錄的第 2、5、10、11 章。書籤的「Contents」（NXP 放最後）、「Table 1. …」略過；對到不到 3 章才退回文字偵測。KSZ8863 第 1～10 章切點與舊版相同。
- NXP：章「1. General description」、圖說「Fig 1.」；圖說正下方的分隔線曾讓圖說位置投票 2:33 判反，投票改為不算細長線；頁尾「Rev. 4 — 日期 N of 52」「legal disclaimers」、版權「© NXP Semiconductors N.V. 2015」（公司在年份前）；每頁頁首不含型號，改為出現在六成以上頁面的短行也算頁首。
- ADI：雙欄頁只取圖說那一欄、置中圖說視為跨欄整頁圖；圖說範圍改用「Figure N」那一行（ADI 把圖裡最後一列標籤和圖說放同一區塊，曾把圖從中間切斷）；首頁最大字是單位「g」，型號改取像料號的大字；頁尾「Rev. 0 | Page 2 of 24」。
- 副標改為首頁上方 1/4、字級 ≥12.5 的非章標題行（只取第二大字會抓到 NXP 內文）；封面中文大標題跨兩欄。
- 七份全面回歸：圖都沒有包到頁首頁尾或商標、沒有過矮；KSZ8863 36 張圖的範圍與所屬小節與舊版逐一相同。NXP、ADI 端到端（Hydrogen 翻譯＋圖中文化＋排版）表格儲存格遺失 0。
- 測試 `VendorsAdiNxp` 3 項。

## 0.44.0（2026-12-07）

使用者：「幫我支援 TI、ST 這類其他廠牌的規格書格式。」——用 TI LM317、TPS54331 與 ST STM32F103C8、LD1117 四份公開規格書（使用者同意下載）實測，原本只認 Microchip 格式。

- 分章（`common.chapter_heads`）：支援「6 Specifications」與「3.0 TITLE」；只取章號依序遞增（最多跳一章）的最長一串，排除 TI 每頁頁尾頁碼（2、4、6…）、TI 腳位表「1 ADJUST」、ST 時脈「8 MHz」「32 PA11」與目錄行。四家五份的章切點都對（KSZ8863 與舊版相同）。
- 圖（`figures`）：圖說支援「FIGURE 3-1:」「Figure 7-1.」「Figure 12.」，跳過圖目錄點線與續頁重複圖號；圖說在圖上方或下方用全書最近距離投票，TI 打平（25:25）時依廠牌慣例；TI 左右並排的圖只取同一欄；邊界改用內文字級與寬度判斷（圖裡的「8 MHz HSI RC」「10/100 MAC 1」「0.1 µF」曾被當成標題或頁碼）；頁首頁尾旁的商標不進圖；Microchip 外框要真的包住繪圖才用。KSZ8863 36 張圖的範圍與所屬小節與舊版逐一相同。
- 頁首頁尾：預設規則加 TI「Product Folder Links」「Submit Document Feedback」、ST「DS5319 Rev 20」「DocID… Rev …」；`init` 另依重複次數找含型號／網址的行寫進 `noise_lines`。
- `init` 自動判斷型號與副標（首頁最大字）、文件編號（DS…／SLVS…／DocID…）、版權、A4／Letter、內文寬度、章號是否帶 `.0`；封面副標只放中文。
- 提示詞、排版、比對的圖表編號改成通用格式（`表 6-1`、`表 5`、`[[FIG 12]]`）；TI／ST 章號不加「.0」。
- 端到端實測 LD1117：翻 2 段＋26 張圖中文化＋排版，表格儲存格遺失 0。
- 測試 `Vendors` 6 項（TI 頁尾頁碼串、ST 的 MHz、Microchip .0、各家圖說與頁尾規則、電容標籤不是小節、通用表名與圖標記）。

## 0.43.2（2026-12-07）

使用者：「別台電腦安裝全域優化系統後，說「把這份 PDF 翻成繁中」也能像這台電腦這個對話一樣處理嗎?少走彎路直接用完這樣?」——檢查發現別台電腦裝完缺 doctrans 的 `pymupdf`、`markdown`（安裝器只裝 markitdown），會卡在圖片與 PDF 步驟；金鑰在各機 local.json 不隨 repo。

- `config/devtools.json`：packages 加 `pymupdf`、`markdown`，imports 也加（`--with-devtools` 會裝、`verify` 會檢查）。
- `doctrans.py check`：檢查套件、Gemini 金鑰、Chrome／Edge，缺的給補法；skill `cds-doc-translate` 第 0 步先跑。
- 測試 `CheckEnv.test_missing_key_reported`。

## 0.43.1（2026-12-07）

KSZ8863 規格書語意審閱後逐條對原書核對時發現：審閱模型的 6 筆待人工建議中 5 筆是誤報或編造數值（VP 編出 2.28／2.52、I²C tsbs／tsbh 對調），自動套用的 19 筆裡也有 1 筆把表 4-15「30-16」改成「15-16」——錯的全都牽涉數字。

- `doctrans_lib/check.py` 新增 `auto_ok`：修正會改動任何數字就不自動套用，交人工對原文。
- skill `cds-doc-translate`：待人工項要對原書頁面逐條確認，審閱模型的建議不可照單全收。
- 測試 `test_review_fix_changing_numbers_not_auto_applied`。

## 0.43.0（2026-12-04）

一般對話把 Microchip KSZ8863 規格書（92 頁）翻成繁中語意整理版後，使用者：「完成後就可以做4了，把這次的經驗與工具等也都整合進去，下次就可以一開始品質就更好。」

- 新工具 `tools/doctrans.py`（入口）＋`tools/doctrans_lib/`（common／translate／figures／check／makepdf）：`init` 用 markitdown 轉文字並依「N.0 章名」自動分區（KSZ8863 實測切點與手動切的 7 個章節邊界完全相同）→ `run` 分段送 Gemini（預設 gemini-4-hydrogen 優先、Flash-Lite 備援；503 等待重試、429 隔天續跑）→ `figures` 擷取原書圖並把圖中英文換成中文（不塗白保留框線、以行分組組標籤）→ `review` 逐段語意審閱並自動套用唯一可對上的修正 → `verify` 比對數字／單位／十六進位／暫存器範圍／章節／識別名稱 → `pdf` 仿原書版面輸出並核對表格儲存格。文件專屬設定（型號、副標、分區、圖中術語修正）放每份文件的 `doctrans.json`，不寫死。
- 內建這次踩到的坑：Gemini 把圖轉寫成 ASCII（改輸出 `[[FIG X-Y]]` 標記）、表名塞進表格第一列或沒空行導致整欄／整張表消失（使用者：「我目前看有發現表格好像弄得不對，其他表格可能也會這樣」）、LaTeX `\_`／`\sim`／`$|x|$` 切錯欄、英文表頭與空白欄造成預設值錯位、原文筆誤被默默更正（使用者：「你怎麼確定是原文本身有筆誤的?」→ 改為加譯註）、bit 與 byte 必須分開比對（使用者：「bytes和bit 不是本來就不同嗎?」）、verify 抓不到「Tray 譯成管裝」這種意思錯所以加 review。
- 新 skill `cds-doc-translate`：何時用、流程、免費額度（2026-12-04 使用者帳號 Rate limit 頁）、交付前檢查清單。
- 測試 `tests/test_doctrans.py` 11 項（上述每個坑一項，不呼叫 API、不需選用套件）。

## 0.42.1（2026-12-02）

B140_TCPERR_Project 對話實際操作 GalilTools 時發現；使用者：「對了，剛剛工具發現的問題你有更新並推送了嗎?」

- **screen.py type 預設一律用剪貼簿貼上**：注音輸入法中文模式時逐字送鍵，連英數也會被吃——在 GalilTools 終端機打 `IHC=>-3`，控制器只收到 `IHC=>`（回 `124 Ethernet handle already in use`）；改用剪貼簿貼上後 `IHA=>-3`、`IHC=>-3`、`TH` 都完整送達（2026-12-02 實測）。`--keys` 保留給不能貼上的欄位。
- 規則（web-sources.md 第 10 節第 7 點）：打字改寫；新增操作習慣——開始選單這類失焦即關的畫面要在同一個指令裡做完（實測分兩次呼叫時選單已關、文字被貼進 Claude Code 輸入框）、操作完 focus 回使用者原本的視窗（使用者：「你最後用完要開回vs code，我才知道你跑完了」）、使用者要跟著學時一次一個動作。
- 測試：`test_download_failure_leaves_no_final_file` 的假 `subprocess.run` 沒擋 `ffmpeg --version` 探測，每次跑全套都在目前資料夾寫出名為 `--version`、內容 `half` 的檔（2026-12-02 repo 根目錄出現兩次）；照同檔第 828 行的寫法略過版本探測。修後全套 607 項通過、不再產生該檔。

## 0.42.0（2026-12-02）

使用者（B140_TCPERR_Project 對話）：「我手上沒有能看到你電腦畫面的工具，你載一下工具，然後D:\Claude\claude-dev-system該專案的全域優化系統也要加入，之後任何電腦都能使用。」接著：「也順便加入可操作整個桌面的工具好了，包括整台電腦能跟使用者一樣的操作，也能軟體並看到與控制軟體等等」。起因是要教使用者操作 Windows 防火牆進階設定（wf.msc）與 GalilTools，規則只能請使用者自己截圖。

- **新工具 `tools/screen.py`**（只用標準庫，ctypes 呼叫 GDI／SendInput，自己寫 PNG）：`list`、`shot [--window] [--front]`、`click`、`move`、`scroll`、`type`、`key`、`focus`、`open`；動作可加 `--shot` 做完再截一張。click 的座標是「上一張截圖」上的像素，自動換算（紀錄在暫存 `cds-screen/last.json`）。
- 本機實測（2026-12-02）：列出 8 個視窗含以系統管理員執行的 wf.msc；整個桌面 1280 寬截圖可讀；記事本「開啟 → 打中英文 → Alt+F4 → 依截圖點『不要儲存』」整套成功、剪貼簿原文字放回。實測後修正兩點：①切前景原本先按一下 Alt，記事本會打開功能表吃掉下一個字 → 改 AttachThreadInput；②注音輸入法開著時逐字送 Unicode，全形「：」卡在組字區 → 有非 ASCII 字自動改剪貼簿貼上。
- **系統管理員視窗保護**：一般權限的程式還原不了也點不到（UIPI，SendInput 不回報失敗，wf.msc 實測還原失敗）→ 動作前查目標視窗權限，是就回 3、提示請使用者自己點或改用指令。
- 規則：core.md「教使用者操作」改為桌面軟體先用 `screen.py shot` 自己截圖，並新增「操作電腦」一條（隱私：優先 `--window`、截整個桌面先說；界線：登入、密碼金鑰、付款、刪除、送出、UAC 由使用者按）；core-detail.md 新增〈操作電腦〉節（封存的 0.28.0 原文不動）；web-quick.md D 段、web-sources.md 第 10 節第 2、7 點同步。
- 測試：`tests/test_screen.py`（PNG 編碼可解回原像素、BGRA→RGB、縮放、截圖座標換算、按鍵名稱、視窗比對、指令列；不動滑鼠鍵盤）。

## 0.41.0（2026-12-01）

使用者：「先把不用金鑰的 grep.app、markitdown、LSP 外掛接上，然後一樣用在exe裡，也把還沒用但有查到的也都記錄下來，下次不同裝置或對話也能繼續做。」

- **grep.app 程式碼搜尋**：`config/web-sources.json` 加 `grepapp`（Vercel 官方、免金鑰、預設開），`websearch.py call grepapp searchGitHub '{"query":"…"}'` 搜一百萬個以上公開 GitHub repo 的真實程式碼（2026-12-01 實測工具名與結果）。web-quick、web-sources.md 2b、skill cds-websearch、設定視窗說明同步。
- **新選用元件「開發工具」**（`installer/cds/devtools.py`＋`config/devtools.json`）：`install.py devtools [--off|--show]`、`install/update --with-devtools`、設定視窗新增勾選區（exe 同一份程式）。內容：
  - pip 裝 `markitdown[pdf,docx,xlsx,pptx]`；core.md 加一行「讀 PDF／Word／Excel／PPT 先轉 Markdown 再分段讀」。
  - 官方 LSP 外掛 `pyright-lsp`、`typescript-lsp`：語言伺服器不在 PATH 就 `npm install -g`；只用 VS Code 擴充功能的機器沒有官方市集（本機實測 `Plugin "pyright-lsp" not found`），先 `claude plugin marketplace add anthropics/claude-plugins-official`。`claude plugin details` 實測 Always-on ~0 tok。
  - verify／status 列出 markitdown、語言伺服器、外掛狀態；沒 npm 或沒 claude 只給 ⚠️。manifest 記 `devtools`（純新增鍵，沒升 MANIFEST_SCHEMA）。
- **查到但還沒接的工具**記在 `docs/tool-candidates.md`（要註冊金鑰的搜尋備援 Jina、Linkup、LangSearch、Serper、Hugging Face 等；同類替代 Ref.tools、Crawl4AI；查過不建議的 Serena、RTK、Gemini CLI、GitHub MCP，附實測來源）。README 安裝流程加第 6b 步「問：要不要啟用開發工具」。
- 測試：`tests/test_devtools.py`（11 項：預設不動、市集補註冊、npm 補裝、重跑不重裝、沒 npm／沒 claude 只警告、外掛失敗設結束碼、verify 抓缺外掛／缺語言伺服器、子命令 show／off、payload 帶設定檔、舊 manifest 補鍵、grepapp 設定）；三處預設來源清單加 `grepapp`。

## 0.40.2（2026-12-01）

使用者：「你再多方管道幫我找找有沒有更多能使用的API或MCP等各式工具……」（查資料途中發現）

- **websearch 認得 Tavily「月額度用完」**：Tavily 免金鑰版改回 `monthly_cap_reached_bonus_eligible`（HTTP 200、isError 沒設），舊判斷只認 `daily_cap_reached`，結果沒換到 `tavily-key`／firecrawl，而是把錯誤 JSON 當搜尋結果印出（2026-12-01 實測重現）。限流判斷改認 `daily|monthly|weekly_cap_reached`。
- 測試：`test_websearch.Chain.test_monthly_cap_text_counts_as_limit`（改前失敗、改後通過）。

## 0.40.1（2026-12-01）

使用者（AI-Search-Fetch 對話）：「好，全域 hook 也照建議改，並推送。」

- **驗證守門在 Windows 用真實路徑跑**：Claude Code 給 Stop hook 的 cwd 可能是小寫磁碟代號（`c:\…`）；AI-Search-Fetch 接上 verifyGate 後第一次觸發，vitest 把 `c:` 與 `C:` 當兩份模組，61 個測試檔全報「Vitest failed to find the runner」（同一指令 cwd 用 `C:` 就 852 過，已重現）。`verify_guard` 執行前用 `os.path.realpath` 正規化專案路徑（本機實測會把 `c:` 轉成 `C:`）。
- 測試：`test_v028.VerifyGate.test_lowercase_drive_cwd_is_normalized`（只在 Windows；改前失敗、改後通過）。

## 0.40.0（2026-11-30）

使用者：「主要成本來源還能在盡可能不失品質的情況下減少嗎?」→「好，先做第 1 項並跑評測」

- **送出前檢查只送關鍵句**：`tools/answer-check.py --excerpt`，hook 提示與 core.md／workflow.md 改成只貼「含年份、數字、來源連結或建議的句子」（照要送出的原文），不貼整份草稿。判斷規則不變；摘錄模式不套「回答太短就放行」門檻（SG_MIN_ANSWER）。
- **評測（新題組 10 題、opus、effort medium、各 1 次）**：整份草稿（0.39.3）對只送關鍵句（0.40.0）——答對 10/10 對 10/10；總 token 1,544,144→1,449,390（−6%）；輸出 10,023→8,279（−17%）；費用 $2.129→$2.034（−4%）；秒數 215.2→194.9（−9%）；送檢查字數 5,182→3,590（−31%）。單次樣本，q9 單題 213k→125k 多半是搜尋次數波動。
- 新增 `evals/fact_eval.py`、`evals/fact-questions.json`（答案已查證）、`evals/results/`（兩組原始結果）。11-29 的舊腳本放暫存資料夾遺失，所以這次放進 repo；數字不能和舊題組直接比。
- 測試：`test_hooks.AnswerCheck.test_excerpt_mode_checks_short_key_sentences`。

## 0.39.3（2026-11-30）

使用者：「看起來沒有照建議設定，這有在預期內嗎?」（設定視窗 claude.ai 同步 skill 全顯示「完整」）→「好，加那個檢查並發新版」

- **根因**：0.38 以前的設定視窗 exe 一鍵更新到 0.39.2 時，新檔案複製進去了，套用卻用 exe 內建的舊安裝程式碼（0.39.1 的 `update_argv` 保護在舊 exe 裡還不存在）→ 沒寫 `skillOverrides`、manifest 停在 schema 3，`verify` 讀檔時在記憶體遷移成 4，照樣全過。這台已用新版 `install.py update` 補上（12 項 name-only、schema 4）。
- **偵測（整類）**：apply 時在 manifest 記 `installerCode`＝執行套用的安裝程式碼指紋（`paths.installer_fingerprint`，`installer/**/*.py` 內容、換行統一 LF、略過 `__pycache__`）。`commands.stale_apply`：來源 repo 版本＝已安裝版本、但指紋不同或缺 → `verify` 列 ❌「上次套用用的是較舊的安裝程式」；重跑 `update` 就消失。比只看 schema 通用：之後沒升 schema 的新套用步驟一樣抓得到。來源版本不同（git pull 了還沒 update）不算。
- **設定視窗開窗自動修復**：偵測到上面情況就先用新程式重新套用一次（`_apply_update_now`，與一鍵更新第 2 步共用），再照常檢查更新。舊 exe 更新後換成新 exe、重開視窗時就會自己補好。
- `appdir.code_changed_since` 改用同一個指紋（原本比檔案大小，CRLF／LF 會不同、同大小改動會漏）。
- 不升 `MANIFEST_SCHEMA`：`installerCode` 是純新增鍵，缺了由 `_fill_defaults` 補；升 schema 會讓 0.39.1／0.39.2 的 exe 讀 manifest 時 RuntimeError。
- 測試：`test_installer.StaleApply`（3 項）；`test_v028.VerifyGate` 記憶體閘門改用替身（原本讀真機記憶體，可用不足 3 GB 的電腦上 3 項失敗；這次本機 2.85 GB 跑全套時發現），另加 `test_low_memory_skips`。

## 0.39.2（2026-11-29）

使用者：「查一下為什麼時間變長了，還有看看用量與速度能不能在更優化」「有沒有辦法沒代價就優化?」

- **hook 啟動加快（行為不變）**：`hooks/usage_guard.py` 檔頭的 `import urllib.request`（連帶 http.client、email、tempfile）佔每次 80～95 ms，只有查用量的 `fetch()` 用到 → 改成在 `fetch()` 裡才載入。PostToolUse 實測中位 181→97 ms（同一份輸入，輸出相同）；每次 Bash／Edit 等工具呼叫後、每則訊息送出時都會跑。
- **送出前檢查加快並修誤判**：`tools/answer-check.py` 的 `_norm_blob` 原本對整段對話紀錄做 `re.sub` 拿掉 `https://www.`；比對用的網址本來就去掉了，留著照樣是子字串，改成只還原跳脫斜線＋轉小寫。用 6 份真實對話紀錄比對 2,193 個網址：`seen_text` 332→237 ms、1,793→1,628 ms 等；結果差 6 個，全是舊版誤判——網址參數裡夾 `https://`（如 `?s_url=https://…`）時舊版把紀錄裡的內層 `https://` 刪掉而比對不到。
- 評估過但不做：搜尋結果去重——只去「內容或網址完全相同」只省 0.9% 印出字數；去掉網址參數再比可省 6%，但那些多半是同頁不同段落的摘錄，會少資訊。
- 測試：`test_hooks.AnswerCheck.test_seen_url_with_embedded_url`。

## 0.39.1（2026-11-29）

使用者（附截圖：v0.32.4 exe 自動更新後跳出「RuntimeError: manifest schemaVersion 4 比本安裝器支援的 3 新」）：「這是甚麼錯誤?能修好嗎?」

- **修正：舊版 exe 自動更新卡死**。原因：第 2 步「套用新版」在 exe 裡用內建的舊安裝程式碼讀已被 0.38.0 升到 schema 4 的 manifest 而丟例外，job 直接結束，第 3 步換 exe 沒跑到，舊 exe 永遠換不掉自己。改成：exe 內建安裝程式碼與 app/ 不同時，改用系統 Python 跑 app/ 的 `install.py update`（`appdir.update_argv`／`run_update`）；第 2 步失敗也照樣往下檢查並換 exe。已發出的 0.38.0 以前的 exe 修不到，需手動下載新 exe 一次。
- 測試：`test_appdir.test_update_uses_new_installer_when_code_changed`、`test_run_update_logs_output_and_errors`。
- 備註：全套測試時 `test_hooks.AnswerCheck.test_same_rules_as_stop_guard` 偶發失敗一次，單跑三次與重跑全套皆通過，未查到原因。

## 0.39.0（2026-11-29）

使用者：「可以把這些加在視窗上，直接讓使用者設定。然後現在不論是回答或是過程，又很常出現英文了，我要一律都繁體中文。」

- **設定視窗新增「claude.ai 同步 skill」區塊**：列出這台實際同步下來的 skill（~/.claude/skills/synced/）與建議清單，每個一個下拉選單（完整／只列名稱／關閉），附中文說明與建議值；「由安裝器依建議自動設定」勾選框（local.json skillOverrides）。只寫使用者在視窗改過的項目；建議清單裡的改成「完整」會寫明 "on"，避免下次更新被補回。匯出／匯入設定檔帶 `skill_managed`、`skill_modes`（值不合法整份不匯入）。實際建出視窗截圖核對版面（13 個下拉、將變更＝無）。
- 視窗「查證守門」勾選框說明更正：0.34.0 起不退回補段，改成下一則訊息時提醒。
- **語言**：語言提醒 hook（PostToolUse）原本只查 agent，主對話寫英文沒有任何機制發現；改成主對話也查——工具呼叫之間的說明文字中文比例低於 0.3 就注入【語言（hook）】（同一則不重複、一場最多 30 次，自己定的）。core.md 語言條加「工具呼叫之間的過程說明」「工具輸出或文件是英文也不跟著寫英文」。這台 settings.json 的 `language` 從 `chinese` 改為 `繁體中文`（`install.py web --language 繁體中文`）。
- 測試：`test_hooks.SubagentLangNudge.test_main_session_english_mid_text_nudged`、`test_gui_model` 的 `test_synced_skills_section`。

## 0.38.0（2026-11-29）

使用者：「好，照 name-only 改」「其他電腦也要照這樣設定，幫我寫進安裝流程」。

- **install／update 自動設定 `skillOverrides`**（官方鍵，https://code.claude.com/docs/en/settings-reference#skilloverrides）：把 12 個 claude.ai 同步 skill（built-in-browser、computer-use、deep-research、docs、docx、google-workspace、import-memory、morning、pdf、pptx、skill-creator、xlsx）設成 `name-only`——只列名稱、不帶說明，功能都在、點名就能用；`chrome-browser` 不在清單（Claude in Chrome 有在用）。實測（只回 OK 的最小對話，寫快取）每場固定成本 14,284→11,561 token；設成 `off` 是 11,397，`name-only` 拿到 94% 的節省而不讓功能消失。
- 清單唯一來源：新檔 `config/skill-overrides.json`（裝到 `~/.claude/claude-dev-system/config/`）。
- 安全規則：只補 settings.json 還沒有的名稱，使用者自己設過的值（不論什麼）不覆蓋、不記；manifest `settings.skillOverridesAdded` 記本工具加了哪些；update 時先移除上次加、值沒被改過的再重補（使用者改過的不改回）；uninstall 只移除本工具加、值沒改過的，變空就移除整個 `skillOverrides` 鍵。`local.json` 的 `"skillOverrides": false`＝這台不要。
- `MANIFEST_SCHEMA` 3→4，新增遷移 `_m3_to_4`（settings 補 `skillOverridesAdded: {}`）；docs/ARCHITECTURE.md、compatibility.md、update.md 的遷移鏈改 0→1→2→3→4。
- 文件：README「安裝」⑤與新裝置流程第 7 步、docs/install.md。
- 測試：`test_installer.SkillOverridesInstall`（安裝後逐鍵相等還原、使用者值保留與不移除、local.json 關閉、3→4 遷移）、`SkillOverridesUnits`；`Preservation.test_existing_usage_guard_hook_not_duplicated` 改成驗「hooks 一字不動、只多 skillOverrides」。

## 0.37.0（2026-11-29）

使用者：「把全域規則檔精簡，降低固定成本」（選「精簡規則檔＋skill 說明」）。

- **固定成本實測**（最小對話「只回 OK」，裝了 vs `--safe-mode`）：裝了系統每場多寫 14,628 token 快取。用 `--append-system-prompt` 分開量：全域 CLAUDE.md 5,611 token（38%）、cds 11 個 skill 說明 1,453 token（10%）；其餘約 7,500 token（52%）是 claude.ai 帳號連結的 13 個 `anthropic-skills:*` 與 Claude Docs 工具，不是這套系統的（這台 589 份對話紀錄裡只用過 `anthropic-skills:chrome-browser` 4 次）。
- 官方〈Best practices〉「Keep CLAUDE.md short」：CLAUDE.md 每場對話都載入，每一行都佔注意力（https://code.claude.com/docs/en/best-practices）。
- **`rules/core.md` 5,713→2,767 字、40→23 行**：每條只留觸發條件、必做動作與可判定門檻；版本註記、實測經過、例子、說明搬走。精簡前全文逐字存到新檔 `rules/core-archive.md`（不自動載入）；`progress-diff.py` 比對舊版 100 句全部找得到、找不到 0。
- **巡檢固定 prompt 不再放在 core.md**（約 250 字每場都帶）：改由 hook 的 `PATROL_PROMPT` 在【背景任務巡檢（hook）】提醒裡帶出——只在派出背景任務時出現；三處逐字相同的測試改檢查 hook、core-detail.md、web-sources.md。
- 拿掉的獨立條目（內容仍在 core-archive.md／細則檔）：「省 token」、「長對話」（壓縮後 hook 會注入開工清單）、「用量收尾」併入「工具後提醒」、「先界定範圍／新增優先於改核心／唯一來源」合併成「範圍與設計」、「純重構／驗證要獨立」合併成「驗證」。
- **11 個 cds skill 的 description 1,297→637 字**：只留做什麼、什麼時候用；舊 description 逐字搬進各 SKILL.md 內文開頭（叫用時才讀），progress-diff 每個 skill 唯一「找不到」的就是那行 `description:`，已確認全文逐字在內文。
- 同步：web-quick.md E 段、core-detail.md 開頭、PROJECT-STATUS.md、rules/README.md。

## 0.36.1（2026-11-29）

使用者：「把那個 README 連結的漏洞補上」（0.36.0 實測 q3 回答寫成 `[README](網址)`，來源出處檢查只認文字含「來源／source」的連結，所以沒查到）。

- `answer-check.py` 來源出處檢查改查**所有 Markdown 連結** `[任何文字](網址)`，加上「來源：網址」；本機（localhost、127.0.0.1）與範例網址（example.com／.org／.net）跳過；裸網址仍不查。
- 驗證：這台真實紀錄重播，檢查範圍 31→193 個連結，標出 6 個（3%）：4 個是那場對話沒打開過、憑記憶寫的外部連結（含 1 個 Google 搜尋頁），2 個是自己 repo 的 Release 頁（邊緣，要求先確認頁面存在可接受）；0.36.0 實測 q3 的 README 連結現在會被查。
- 測試：`test_hooks.AnswerCheck.test_source_links_must_have_been_seen_this_session` 加 README 連結、本機與範例網址案例。

## 0.36.0（2026-11-29）

使用者：「有辦法用量也省點嗎?你要不要在找找辦法」（前一輪實測：3 題查證題裝了系統合計 $1.68、沒裝 $0.88）。

- **用量拆解（實測 6 場）**：查證題的費用 60～75% 是「寫快取」＝每一步新塞進對話的內容（搜尋與抓頁結果、讀進來的檔、規則、hook 提醒），輸出與檢查本身占少數。
- 官方〈Manage costs effectively〉（https://code.claude.com/docs/en/costs）建議：先用腳本篩過再交給 Claude（Offload processing to hooks and skills）、把不常用的指示從 CLAUDE.md 移到按需載入的地方（Move instructions from CLAUDE.md to skills）、冗長工作交給 subagent。
- **`websearch.py search` 印出量減少**：每筆 1,500→800 字、總量 20,000→10,000 字（數字自己定的；完整結果照舊存檔，`--grep` 可找）。用這台 7 天內 14 次真實搜尋存檔重算：平均印出 15,268→9,600 字（省 38%）。
- **主對話不再每場整份讀 `web-quick.md`**（約 8,300 字）：一般搜尋照 core.md 直接用 `websearch.py`（換索引、截斷先 `--grep` 的要點寫進 core.md 那條）；要即時數值 API、影片、教操作、台灣在地事實或升級鏈細則時才用 Grep 讀對應段。agent 拿不到 core.md，仍在上網前讀它（報告守門與 agent-audit 的檢查不變）。壓縮後開工清單第③點同步改。
- 沒採用：抓頁交給 Haiku subagent 摘要（官方第三條）——摘要會失去逐字引用，來源網址也不在主對話紀錄裡，送出前的來源出處檢查會失效。
- 測試：全套通過；`test_docs_consistency`、`test_websearch` 照舊通過。

## 0.35.0（2026-11-29）

使用者：「你要不要在github和上網找看看這方面的問題其他人都是怎麼平衡的，再更優化，我指的不只有關於第 1 點收窄，而是整個查證問答與回覆的做法。」

查到的做法（都有讀原文）：
- GroundCheck（github.com/frizfealer/ground-check，Claude Code plugin）：同樣是「UserPromptSubmit 注入規則＋Stop 驗證」兩段；驗證的是**引用的東西這場對話真的打開過**（不是只看有沒有附），而且「Mostly warn-only」，只有引用內容明確對不上才擋，擋也有重試上限。
- Anthropic〈Reduce hallucinations〉（platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/reduce-hallucinations）：允許說不知道、每個說法附引用，找不到支持的引用就收回那句。
- Chain-of-Verification（ACL Findings 2024，aclanthology.org/2024.findings-acl.212）：草稿 → 列查證問題 → 各自獨立回答 → 定稿；效果好但成本高。
- SEVRA（arxiv.org/abs/2606.19808）：驗證要挑著做，每題都驗會浪費、甚至改壞答案；結論是先把第一次回答做好，再挑風險高的驗。

這次採用：
- **`answer-check.py` 加來源連結出處檢查（照 GroundCheck）**：每個 `[來源](網址)`／「來源：網址」必須出現在這場對話的工具結果、工具參數、使用者訊息或 24 小時內的 websearch.py 存檔；Claude 自己前面寫過的文字不算。只查當作來源的連結（查全部網址時誤判多是 claude.ai 設定頁、localhost、網址後黏著中文）。對話紀錄自動找 `~/.claude/projects/<目前資料夾>/` 最新的 .jsonl，可用 `--transcript` 指定。
- **一次呼叫做完**：草稿改從標準輸入讀（`answer-check.py --prompt "…" <<'EOF' … EOF`），原本 Write＋Bash 兩次模型呼叫變一次，草稿檢查的額外用量約減半。
- 沒採用：Chain-of-Verification 的獨立查證問題（每題多好幾次呼叫，太貴）；Stop 擋下（使用者 0.34.0 已決定不在原回答下面補段）。
- 驗證：這台真實紀錄重播，含來源連結的回答 18 則、31 個連結，標出 1 個（Google 搜尋結果頁被當來源，該頁沒打開過），抽查沒有誤判；樣本少，因為 `[來源](網址)` 格式是最近才開始用。
- 測試：`test_hooks.AnswerCheck.test_source_links_must_have_been_seen_this_session`、`test_stdin_and_transcript_lookup`。

## 0.34.1（2026-11-29）

使用者：「速度稍慢、用量稍多。大概是慢與多多少?」→ 實測草稿檢查每則多 2 次模型呼叫（中位數多約 14 秒；單純問答用量約 3 倍）；使用者：「照第 1 點收窄」。

- 【送出前檢查（hook）】只在問數字／事實或問建議時提醒：新增 `SG_ASK_FACT`（多少、幾點、幾公、哪一年、何時、多久、價格、費用、營業時間、支不支援、預設值…）；一般問句（嗎、？、什麼、怎麼、為什麼）不再提醒。
- `SG_ASK_RECO` 收窄（Stop 建議守門後備、answer-check.py 共用同一條）：拿掉多半出現在交代工作指令裡的「方案、優化、方法、做法、如何、怎麼做、改良」（真實紀錄「方案」144 次、「優化」105 次），改成「建議、推薦、該不該、值不值得、比較好、哪個／哪種…好或適合、選哪、有什麼方法…」。
- 修 0.34.0 的浪費：巡檢排程每幾分鐘自動送一次，內容有「最新輸出」也會觸發（真實紀錄 2542 則提示裡 1339 則是巡檢）；排程訊息（`session_crons`、`巡檢` 開頭）與 skill 展開不再提醒。
- 驗證：這台 2542 則真實提示重播，觸發從 1672 則（65%）降到 143 則（5%）；只看使用者自己打的訊息是 8%。
- 測試：`test_hooks.RecoNudgeAndWebSearch.test_nudge_narrowed_to_facts_and_advice`。

## 0.34.0（2026-11-29）

使用者：「剛剛下面又多一段補充，這個也要改，能不能在寫出來給使用者看前就先把所有處理好，確定可以後再一次傳就好了，這樣也不用再補充甚麼的，也不要讓整個回覆看起來很亂。」；中途追加：「『記下來，下一則再提醒』這樣也不對阿，沒有改到我要的點」。

- **查證結果**：Claude Code 沒有能扣住整則回答、檢查完才顯示的 hook——`Stop` 在回答顯示之後；`MessageDisplay` 邊串流邊一批一批處理、只改畫面、Claude 看不到（https://code.claude.com/docs/en/hooks）。0.33.0 只把補段縮短，沒有解決「會補段」本身；同一問題修第二次＝方法錯，改方法。
- **新工具 `tools/answer-check.py`（送出前檢查）**：會寫到年份／數字／建議的回答先用 Write 寫成暫存草稿，跑 `answer-check.py --file <草稿> --prompt "<問題>"`，照它列的改到通過才送出。檢查都在同一輪、正式回答之前做完，使用者只看到檢查過的那一份。判斷規則直接載入 `hooks/usage_guard.py` 的 `sg_judge`／`sg_reco_judge`（唯一來源，不另寫一份）。
- **UserPromptSubmit【送出前檢查（hook）】**（取代 0.33.0【查證格式（hook）】）：使用者在問問題或問建議時每題都提醒走草稿檢查（拿掉 20 分鐘節流，否則後面的題目會漏）。
- **Stop 的查證守門、建議守門、grep 守門不再退回**（退回只能在原回答下面補一段）：判出漏了只記下，使用者下一則訊息時注入【上一則回覆檢查（hook）】（只給 Claude 看、畫面上不多任何一段），這是沒跑草稿檢查時的後備，不是主要做法。驗證守門（改了程式但測試失敗）照舊退回，因為那是回去修程式，不是補格式。
- 0.33.0 的 `SG_APPEND_RULE`（補段最多 5 行）刪除，已不會補段。
- 規則：`core.md`「上網查資料」、`web-quick.md`、`web-sources.md` 第 7 節、`workflow.md` hook 標籤表、README 改成「回答只送一次，送出前用 answer-check.py 檢查好」。
- 測試：`test_hooks.AnswerCheck.test_same_rules_as_stop_guard`、`RecoNudgeAndWebSearch.test_nudge_every_question_asks_for_draft_check`、`test_stop_format_guard_never_blocks_and_feedback_is_silent_next_turn`；`test_hooks_audit.N_MainPaths.test_stop_shape` 改驗 Stop 不輸出、下一則才提醒。

## 0.33.0（2026-11-28）

使用者：「我發現現在會很常沒用到外掛的那些搜尋工具，還有有時候下面會再多一段補充的文字，看得很亂」。

- **搜尋工具沒被用到的根因**：`web-quick.md` A 段第一段說改用 `websearch.py`，第二段又寫「一般問題內建 `WebSearch`／`WebFetch` 起手」，`web-sources.md` 1-0／1a 節也還是「內建永遠先用」——規則互相矛盾，Claude 照具體的那條走內建。改成 `websearch.py search` 起手、內建只當腳本失敗後的退路（`WebFetch` 仍用來拿開放 API 的 JSON）。
- **新 PreToolUse 守門【搜尋工具（hook）】**：`HOOK_SPECS` 的 PreToolUse matcher 改 `SubagentHandback|WebSearch`；這場對話還沒跑過 `websearch.py` 就呼叫內建 `WebSearch` → 擋一次（`permissionDecision: deny`）並給腳本指令；跑過腳本、已擋過一次、或沒裝 `websearch.py` 都放行。
- **「下面多一段補充」的根因**：Stop hook 退回時原回答已顯示，補的字只能接在下面。`~/.claude/state/source-guard.log` 84 次退回有 36 次是建議守門，問題多是「還在跑嗎」「同意」「送出了，你確認看看」，只因回答裡有「方案 1」「下一輪改」就被退回。修法：
  - 建議守門只在使用者這題在問建議／做法時才看（`SG_ASK_RECO`：建議、怎麼做、如何、要不要、哪個、方法、做法、改良…）。
  - 使用者訊息先去掉系統夾帶的 `<browser_instruction>`、`<system-reminder>` 等區塊再判斷；壓縮後的摘要（「This session is being continued from a previous conversation」）算系統訊息，不當成提問。
  - 退回訊息加 `SG_APPEND_RULE`：補的字不重述原回答、不加「補充／來源／更正」標題、只寫要補的項目、最多 5 行。
  - 新 UserPromptSubmit 提醒【查證格式（hook）】：使用者在問建議／做法時先提醒每項標〔已查證〕／〔未查證〕，第一次就寫對（同對話 20 分鐘一次，門檻自己定的）。
- 驗證：這台 48 份真實對話紀錄、4305 輪重播，建議守門退回 210 → 97 次，沒有新增退回；查證守門 54 → 55（原本先被建議守門擋下的那一輪改由它判）。
- 測試：`test_hooks.RecoGuard.test_reco_only_when_user_asks_for_advice`、`test_injected_blocks_are_not_the_users_words`、`test_block_reason_asks_for_short_append`、`test_hooks.RecoNudgeAndWebSearch`（3 個）。

## 0.32.4（2026-11-28）

使用者：「所以其他電腦例如是0.32.0的版本exe，可以不用下載新的exe，直接開啟原本的exe升級到 0.32.3嗎?」→ 讀碼發現 0.32.3 的說法錯了；使用者選「不建（master 橋接分支），舊電腦手動下載」。

- **更正 0.32.3 的說法**：0.32.3 寫「舊 exe 的 exe 更新走 Releases 不受影響」是錯的——`_check_updates` 規則版本讀不到就直接 return，連 exe 新版都不查。**0.32.2 以前的 exe 無法自己升級**，每台電腦要到 Releases 手動下載一次新版 exe（之後就能自己更新）。
- **修根因**：`installer/gui.py` `_check_updates` 規則檢查失敗時仍查 exe（`update_plan` 判 `exe_only` 就提示換 exe），以後 GitHub 端規則網址出狀況，0.32.4 以上的 exe 仍能自己換新 exe 自救。
- 測試：`test_gui_audit.GU10_UpdatePlan.test_rules_error_still_checks_exe`。

## 0.32.3（2026-11-28）

使用者：「你可以把這8個有連到github的專案主分支名稱都統一改成main嗎?」

- **主分支 `master` 改名 `main`**（GitHub 端用分支改名，預設分支、PR、網頁連結自動轉）：`installer/cds/appdir.py` 的 `BRANCH` 改 `main`（規則更新讀 `raw.githubusercontent.com/<repo>/main/config/VERSION` 與 `archive/refs/heads/main.zip`）、`tests.yml` 觸發分支、README／ARCHITECTURE／CLAUDE.md／視窗記錄字樣。
- **舊版 exe（≤0.32.2）注意**：GitHub 官方文件「raw file URLs are not redirected」，舊 exe 的「檢查規則更新」會顯示連不上 GitHub（404，不會壞）；「exe 更新」走 Releases 不受影響，更新到本版 exe 後恢復。git clone 安裝的裝置要照 GitHub 改名說明改本機分支（`git branch -m master main`、`git fetch origin`、`git branch -u origin/main main`、`git remote set-head origin -a`）。
- 測試：`test_docs_consistency` 改驗 `tests.yml` 的 push 分支是 `main`。

## 0.32.2（2026-11-28）

使用者：「C:\Users\88691\Documents\Claude\CLAUDE.md 現在還有需要留嗎?還是這個專案的優化系統能整合這個?就可以把它刪掉了」→ 回覆整合方式後使用者：「好」。

- **Windows 專用規則（新）**：`rules/core-windows.md`（pwsh 7 特性、碼頁 950 下 `.ps1` 存 UTF-8 with BOM、`Get-Content -Encoding UTF8`、Bash 啟動 pwsh 先設 OutputEncoding）。`payload.core_rules` 只在 Windows 把它接在 core.md 後面併進全域 CLAUDE.md；Mac／Linux 不併。原本放在使用者 `Documents\Claude\CLAUDE.md`，只管得到那個資料夾底下的專案。
- 測試：`tests/test_core_windows.py`（win32 有、darwin／linux 沒有）。

## 0.32.1（2026-11-28）

Stock-web 健檢 QA2-13：已停用的任務看板檔列在 `bigFileExceptions` 例外清單裡，盤點每次仍列成「問題」，掩蓋真正的問題訊號。

- **project-scan 讀例外清單**：大檔檢查改讀專案 `.claude/dispatch-config.json` 的 `projectAutomation.bigFileExceptions`（唯一來源 `hooks/usage_guard.big_file_exceptions`）；列在例外裡（原因非空白）的大檔不算問題，報告另列「已知例外」段附原因。讀不到時照舊全部列問題。
- 測試：`tests/test_tools_scan.py` 加 BigFileExceptions。

## 0.32.0（2026-11-25）

使用者：「不要每次讀取提示詞……讓claude每次都讀取我的提示詞MD檔……先去看MD檔修改時間跟之前時間比對，如果是新版的就重新讀取」→ 查證後回覆：CLAUDE.md 本來就只在對話開始讀一次、之後走快取（code.claude.com/docs/en/prompt-caching：「reads these files at session start and holds them in memory. To reload them, run /clear or /compact, or restart」），整份用 hook 重新注入不省 token、壓縮時還會被摘要掉（docs/en/context-window：hook 加的 context「Summarized with the rest of the conversation」，CLAUDE.md「Re-injected from disk」）；建議只做「改過就提醒」的小版本 → 使用者：「可以做」。

- **規則已更新提醒（UserPromptSubmit，新）**：`rules_reload_msg`——每場對話第一則提示記下會載入的規則檔修改時間（全域 `CLAUDE.md`，以及工作資料夾往上每一層的 `CLAUDE.md`、`CLAUDE.local.md`、`.claude/CLAUDE.md`）；之後每則提示比對，有檔案改過或新出現就注入【規則已更新（hook）】列出檔案，請 Claude 先 Read 新版、衝突時照新版；同一次修改只提醒一次（修改時間有變就算，含換回舊檔）。SessionStart 的 compact／resume 重設基準（Claude Code 那時會重讀 CLAUDE.md）。狀態在 `state/rules-reload.json`，7 天沒動的對話記錄清掉。
- 實測（暫存 CLAUDE_CONFIG_DIR 跑真的 hook）：第 1 則不提醒；改專案 CLAUDE.md 後下一則提醒；再一則不重複；改檔後壓縮再送不提醒。
- 文件：`rules/workflow.md` 標籤表與 hook docstring 加【規則已更新（hook）】。測試：`tests/test_v028.py` 加 RulesReload 5 項。

## 0.31.1（2026-11-25）

使用者：「腳本可用也是一樣先用免金鑰，不能用免金鑰才改用金鑰版嗎?」——search／fetch 是，但 `call`（context7 等）原本只呼叫指定的那一個，免金鑰限流就直接失敗。
- `websearch.py call`：指定免金鑰版而它限流或額度用完時，自動改用同一家的 `-key` 版；非限流錯誤不換；指定 `-key` 就只用它（`call_with_fallback`）。
- 測試：`tests/test_websearch.py` 加 CallFallback 4 項。實測 `call context7 resolve-library-id` 用免金鑰版成功。

## 0.31.0（2026-11-25）

使用者：「最後這條是『規則』可以改成強制機制嗎?建議這樣做嗎?」「設定視窗的聯網區還寫著『MCP 已註冊／未註冊』……文字部分你也改一下，不要讓人誤會。」

- **截斷守門（Stop，新）**：`grep_guard`——這一輪有 websearch.py 的輸出被截斷（含「只印前」與「來源伺服器」），回答寫了「未能確認／無法確認／查不到／找不到／沒有提到／未提及…」，而截斷之後沒有 `--grep`、沒有 Read 存檔、也沒有指令讀過存檔 → 退回一次（沿用【查證守門（hook）】標籤，記進 source-guard.log 的 block-grep）。只在「下了查無結論」時檢查，正常回答不受影響。Stop 順序：驗證守門 → 截斷守門 → 查證／建議守門。
- **設定視窗聯網區**：script 接法時標題改成「tools/websearch.py 用到才呼叫，不註冊 MCP」、統計「腳本可用 N」，每個服務顯示「腳本可用（不註冊 MCP，用到才呼叫）＋金鑰版」或「未啟用（勾選並套用後腳本即可使用）」；mcp 接法維持原本的已註冊／未註冊。`gui_model.read_state` 的 web 多 `transport`、`script_servers`（讀 websearch-servers.json 的名稱，不讀金鑰）。實測：背景建出視窗讀到標題「共 7 個服務：目前開啟 7、腳本可用 7」。
- skill cds-websearch 與 web-quick.md 註明這條由 hook 檢查。
- 測試：`tests/test_v028.py` 加 GrepGuard 5 項（沒 grep 退回、grep 後放行、Read 存檔放行、沒寫查無結論放行、第二次不擋）。

## 0.30.1（2026-11-25）

使用者：「很長的結果會存成檔案，只印前段，不再整包塞進對話。這樣不會導致遺漏部分查證的重要資訊嗎?」——查證後確認是真的漏洞：MCP 在 5 萬字內會整包放進對話（code.claude.com/docs/en/mcp：「saves a successful result … to a file once it's longer than 50,000 characters」），0.30.0 的腳本卻一律只印前 6,000 字，一次 parallel 搜尋（實測 27,406 字、10 筆）只看得到前一兩筆。

- **search 每筆都列**：parallel／tavily／firecrawl 的 JSON 整理成每筆「標題、網址、摘錄」（每筆最多 1,500 字，自己定的），10 筆約 15k 字全部看得到；預設印出上限 search 20,000、其他 8,000。
- **抓頁取出正文**：firecrawl 回 `{"markdown":"…"}`、tavily_extract 回 `results[].raw_content`，整頁擠在一個跳脫字串裡＝只有一行，grep 與標題都失效；改成先取出正文、還原換行再存檔，原始 JSON 另存 `.raw.json`。
- **`--grep "詞1|詞2"`**：只印全文中含這些詞的段落（附行號）。實測 Python 3.14 What's New 全文 293,038 字，`--grep "PEP 779"` 直接找到第 114 行原句。
- **截斷時列出後面的段落標題**（去掉 ¶ 連結），並提示「要的事實不在上面時，用 --grep 或 Read 存檔，確認全文都沒有才可寫〔未能確認〕」；同一句寫進 skill cds-websearch 與 web-quick.md 工具對照。
- 實測順帶確認：tavily 免金鑰額度用完時，腳本自動改用 tavily-key 成功。
- 測試：`tests/test_websearch.py` 加 4 項（每筆都列、三家格式、正文還原後 grep 找得到、截斷附標題與 grep 模式）。

## 0.30.0（2026-11-25）

- **web-quick.md A 段開頭加「工具對照」**：parallel／exa／tavily／firecrawl／context7／deepwiki／mslearn 都改用 `tools/websearch.py`（skill cds-websearch），免費優先與換 -key 由腳本做；內建 WebSearch／WebFetch 仍可當第一步或退路。起因：0.29.0 並存比較時，擋掉 MCP 那組一次都沒用腳本（規則只寫 MCP 名稱）。
- **重跑擋掉 MCP 那組（3 題，medium，各 1 次）**：pwsh、docs 兩題改用 `websearch.py fetch`，py314 用內建 WebSearch；判定 6/6；token 501,644、費用估算 $0.86、101 秒（只用 MCP 那組 628,879、$1.10、96 秒）。
- **拿掉本系統註冊的 12 個 MCP（使用者選「全部 12 個都拿掉」）**：`local.json` 新增 `webTransport`（`script` 預設／`mcp`），`install.py web --web-transport mcp|script` 切換。script 時 `sync_mcp` 不註冊、並移除本工具先前註冊的 MCP，伺服器清單仍由 `desired_servers()` 寫進 `websearch-servers.json`；`verify` 在 script 時檢查清單筆數。設定視窗的聯網區仍顯示「已註冊／未註冊」，script 時都是未註冊（屬正常，視窗文字未改）。
- 規則：web-quick.md 工具對照改寫成「預設不再註冊 MCP」；web-sources.md 開頭加接法說明；README 聯網來源段落；selftest.json 5 個 expect／warn 同時接受 `websearch.py search|fetch|call …`。
- **本機實測（拿掉後，新對話）**：`/context` 28.4k → 24.6k，MCP server instructions 4.5k → 0.7k（剩下的是 claude.ai 的 Claude Docs 連接器，不是本系統的）；API 每個請求 41,657 → 34,492（−7,165，約 17%，跑兩次相同）；`websearch.py search` 照常可用。
- 測試：`tests/test_installer.py` 新增 ScriptTransport 3 項（預設不註冊但寫清單、mcp→script 移除註冊、錯誤值拒絕）；測 MCP 註冊行為的 6 個測試類別加 `@mcp_transport` 固定 transport＝mcp。

## 0.29.0（2026-11-25）

使用者：「擋掉搜尋類 MCP這部分，有辦法不要看專案擋掉，而是要用到搜尋類時再呼叫嗎?」→「你查證可行性」→ 選「先並存測試」；tavily 免金鑰「你再去查看看有沒有解決辦法」。

- **新工具 `tools/websearch.py`＋新 skill `cds-websearch`（第一階段：與現有 MCP 並存）**：腳本直接當 MCP Streamable HTTP 客戶端（只用標準庫），呼叫本系統註冊的同一批伺服器。`search`／`fetch` 依 parallel → exa → tavily → firecrawl，每家先免金鑰、限流或額度用完（HTTP 429／402／5xx，或內容含 daily_cap_reached 等）換同家 `-key`，非限流錯誤直接換下一家；`tools <伺服器>` 用到才查參數；`call` 呼叫任意工具；完整結果存 `~/.claude/state/websearch/`（保留 7 天），只印前 6,000 字。skill 平常只佔一行說明，用到才載入。
- 可行性實測（2026-11-25）：12 個伺服器全部可用，搜尋 0.7～2.7 秒、抓頁 0.5～3.7 秒，內容與 MCP 相同。tavily 免金鑰原本回 401，是原型漏帶 header；官方 docs.tavily.com/documentation/keyless：「Send a request with the X-Tavily-Access-Mode: keyless header」，安裝器本來就有帶。tavily 免金鑰額度用完時回 200＋`daily_cap_reached`（不是錯誤碼），腳本以內容判斷。
- **伺服器清單唯一來源不變**：安裝器 `web.desired_servers()` 同步 MCP 時另寫 `<CLAUDE_HOME>/claude-dev-system/config/websearch-servers.json`（含金鑰，跟 local.json 一樣只在本機）；聯網來源關閉或解除安裝時刪除。
- **並存比較（2026-11-25，3 題查資料題 × 2 條件，medium，各 1 次）**：「只用 MCP」（skillOverrides 關 cds-websearch）對「擋掉本系統 12 個 MCP」（deniedMcpServers）：答案判定 6/6 對 6/6；token 628,879 對 405,777（−35%）；費用估算 $1.10 對 $0.68（−38%）；時間 96 對 129 秒（+34%，一題派了 agent）。**擋掉那組一次都沒用 cds-websearch**，改用內建 WebFetch、Agent、curl：兩組第一步都讀 web-quick.md，而規則只寫 MCP 工具名稱。
- 下一步（未做）：web-quick.md 的工具選擇改指向 websearch.py，重跑擋掉那組確認真的會用腳本，再決定是否拿掉搜尋類 MCP。
- 測試：`tests/test_websearch.py` 12 項（換家順序、限流與額度用完、SSE 解析、存檔截斷、安裝器清單往返）。

## 0.28.1（2026-11-25）

使用者：「先做『小修只驗證一次』『用 medium 重跑評測』這兩個就好了」。
- **小修只驗證一次**：core.md「依改動大小分級」的小修改成「改完只針對改動處驗證一次，不再全專案搜尋、不重複確認」。依據只有 coding-eval 第一輪一筆（tiny 題 with 19 秒／5 輪、without 10 秒／4 輪，多出來的是全專案搜尋與 `--help`），自己加的，用 medium 重跑校正。
- **`install.py coding-eval --effort <level>`**：覆蓋設定檔的 effort（兩條件同一個值）。設定檔仍是 high（和第一輪可比）；使用者沒設 effortLevel，平常是 Opus 5.5 預設 medium（code.claude.com/docs/en/model-config：medium「fits day-to-day engineering work with a clear scope」）。
- 測試：`tests/test_v028.py` 加 1 項（--effort 覆蓋到每一場指令）。
- **2026-11-25 medium 重跑結果（每題每條件 1 次，with 已含新的小修規則）**：隱藏測試 5/5 對 5/5；token 1,395,618 對 853,657（1.63 倍，high 那輪 1.98 倍）；總時間 186 對 179 秒（1.04 倍，high 那輪以 duration_ms 算 274 對 226 秒＝1.21 倍）。tiny 題 with 12.6 秒對 without 7.9 秒，改完不再跑 `--help` 驗證，但改前多一次 Grep；這個變化分不清是新規則還是 medium 造成的（兩者同時改、只有 1 次）。

## 0.28.0（2026-11-25）

使用者（2026-11-25）問「在寫程式上，有無安裝該專案的優化系統會有甚麼差異?」「讓耗時、效能、品質、精確取一個平衡」，同意 main 提的改法（「好，可以」）；另要求「無論思考、回覆都統一要繁體中文」「這些部分可以不用一直顯示，等到使用者特別提到在列出來就好」「引用原文時，也要再加上這段原文的整理後的意思，用繁體中文寫出來」。依據：官方 best-practices「If something has to happen every time, make it a hook」、ETH Zurich 研究（常駐指令讓推論成本增加 20% 以上、解題率沒有提升）。

**更新後會感覺到的行為改變**
- **回覆變短**：查證型回答不再固定附「來源」「查證過程」「我的補充／推測」三段，改成關鍵數字旁的行內連結；引用外文原文時多一句「意思：」中文整理。說「列出來源」「怎麼查的」才展開完整段落。查證守門與建議守門的退回訊息跟著改。
- **小修不再跑重流程**：core.md 新增「依改動大小分級」——小修（1 個檔、不改介面、約 30 行內）只跑相關測試，不上網查做法、不派驗證 agent；「先找現成做法」只用在中改以上或技術上不確定時。門檻是自己定的，待 coding-eval 校正。
- **驗證守門（新，Stop）**：專案 `.claude/dispatch-config.json` 設 `"verifyGate": {"command": "…", "timeoutSec": 120}` 後，這一輪用 Edit／Write 改過程式檔就自動跑它，失敗退回一次（舊有失敗寫明即可）。沒設就完全不跑。逾時、記憶體不足不擋；用 Bash 改的檔偵測不到。Stop hook 時限因此從 15 秒改為 180 秒（`settings_ops.HOOK_TIMEOUTS`，`update` 後生效）。
- **語言**：core.md 新增「思考、回覆、agent 報告、commit 訊息一律繁體中文」；`install.py web --language 繁體中文` 寫入 `settings.json` 的官方 `language` 鍵（`--language off` 或解除安裝只移除本工具寫的、沒被改過的值）。思考語言沒有官方設定，只能靠規則。派工補充也帶上思考語言與「意思：」格式。
- **core.md 精簡（第 4 項）**：上網查資料、影片、背景任務巡檢、教操作、專案自動化、工具後提醒六條縮成「觸發條件＋必做一步＋細則在哪」，瘦身前的短版原文逐字搬到 `core-detail.md` 各章（新增〈影片〉〈工具後提醒（hook）〉兩章）。`progress-diff.py` 比對兩次：108 句、100 句全部找得到、0 句遺失。core.md 12,931 → 11,550 位元組（0.27.0 是 11,574，這版多了「語言」「分級」兩條仍比較小）。省 token 不是目的（0.10.x 實測差異在雜訊內），目的是讓常駐規則少一點、每條更常被照做。
- **規則觸發統計（第 5 項，新工具 `tools/rule-stats.py`）**：hook 所有輸出改走同一個 `_emit`，順便把輸出裡的每個標籤附加一行到 `state/rule-hits.log`（時間、事件、標籤、是否退回；超過 1 MB 改名 `.1`）。`rule-stats.py [--days N] [--json]` 對照 `workflow.md` 標籤表，列出每個提醒的觸發／退回次數與最後一次、紀錄期間內沒觸發過的。只列清單，要刪哪條由使用者決定。從這版才開始記，要累積幾週再看。
- **寫程式對照評測（第 1 項，新子命令 `install.py coding-eval`）**：`config/coding-eval.json` 5 題（bugfix、shared-fn、refactor、feature、tiny；共用一個小型 Python 專案＋隱藏測試），`installer/cds/codingeval.py` 沿用 selftest 的執行與解析函式。「沒裝」的對照組用官方 `claude --safe-mode`（cli-reference：CLAUDE.md、skills、hooks、MCP 都不載入，登入與內建工具照常），兩條件固定 `--model opus --effort high`、同一組 allowedTools。只在 repo 裡跑（題目檔沒進安裝 payload）。
  - **2026-11-25 第一輪結果（每題每條件 1 次）**：隱藏測試 5/5 對 5/5；token 合計 1,519,961 對 768,444（1.98 倍）、秒數 300 對 232（1.29 倍）；最小的 tiny 題 33 秒對 11 秒。多出來的幾乎是輸入端固定開銷（每場快取建 27k～37k 對 7k～17k），輸出 token 差不多（23,786 對 20,771）。樣本太小，不能拿來判斷品質（REALM 2026：288 次仍偵測不到 30pp 以內的差異）。
  - 已知：`selftest.default_runner` 會把外層 session 的 `CLAUDE_*` 變數傳給子程序（coding-eval 已用 `clean_env()` 拿掉，selftest 沒改）。
- 設定視窗還沒有語言選項（只有指令）。

**其他**
- `config/selftest.json`：拿掉 5 題對「查證過程」的期望（精簡格式不再固定寫）。
- 修：0.28.0 開發中的測試把 log 寫進真實 `~/.claude/state`（verify-gate.log、source-guard.log 多了 4 行「台北 101」）；測試改寫暫存資料夾，已清掉那些行。
- 測試：`tests/test_codingeval.py` 18 項；`tests/test_v028.py` 16 項（驗證守門 7、Stop 時限 1、退回訊息 2、語言 3、觸發紀錄 3）；`rules/workflow.md` 標籤表與 hook docstring 加【驗證守門（hook）】（`test_docs_consistency`、`test_hooks_audit` 會抓）。

## 0.27.0（2026-11-12，視窗會自動換 exe）

使用者（2026-11-11）交辦全方位健檢，原話：「對目前開啟的整個專案進行一次地毯式、全方位、深層次的完整檢查與改善」「不可只提出建議而不處理。對於已確認且可安全修復的問題，應實際修改並驗證。」完整問題清單與逐條處理結果在 `PROJECT-AUDIT-REPORT.md`，最終狀態在 `PROJECT-STATUS.md`。

做法：6 個唯讀稽核 agent 分模組查出 101 條、main 自己實跑確認 4 條 → 5 個 agent 分模組修（各在自己的 git worktree）→ 合併後用稽核時的 19 支重現腳本重跑確認 → 另派 1 個沒參與修正的 agent 審查整批修改，又找到 7 條並修掉。測試從 187 項變成 486 項。

**更新後會感覺到的行為改變**
- `install.py web --key …`（以及 `--env`、`--key-mode`、`--usage-guard`）在聯網來源**還沒啟用**時只存偏好，不再順便註冊 6 個 MCP、改 `env`。要啟用仍是不帶參數的 `install.py web` 或 `--with-web`。
- `install.py web --usage-guard on|off` 立即增刪 hook（原本要再跑一次 update；中間 verify 會有 7 條 ❌）。這個開關關的是**整支 hook**（7 個事件），視窗上的標示也改了。
- `uninstall --restore-backup` 只認安裝那一次留下的備份；安裝前沒有 settings.json 或那份備份已不在時**不還原**並說明原因（原本會把 7 條指向已刪腳本的 hook 寫回去）。
- `uninstall` 遇到 MCP 移除失敗回結束碼 1、保留紀錄可重跑（原本照樣印完成）。之後 `status`／`verify`／`web`／視窗會說「上次解除安裝沒有完成」。
- 安裝、更新、解除安裝在寫入前先檢查 settings.json 與 CLAUDE.md，不合格整個不動（原本裝到一半才失敗）；同一個設定目錄同時只跑一個，第二個回結束碼 2。
- 用量讀不到、而上次讀到的數字重置時間已過時，不再每一則提示都叫你收尾。
- `progress-diff.py` 判定變嚴：數字、日期、否定字被改會列「疑似改寫」，有遺漏或疑似就 exit 1，讀檔失敗 exit 2。
- `resgate.py`：`same_project` 不再把上層資料夾當同專案；`done` 找不到編號回 1；`run -- npm／npx／tsc` 在 Windows 跑得起來了。
- `cleanup.py`：還在用的 worktree（有被忽略的真檔、沒有自己的 commit、24 小時內動過）不再列為可刪。
- 視窗：數值填錯會顯示「表單有誤」而不是無聲退回舊值；套用失敗時不會自動關窗；開窗的自動檢查也會查 exe 有沒有新版。

**安裝器（`installer/cds/`）**——稽核 IN-01～15 與 main 實跑的還原備份問題
- 還原備份：備份紀錄加選用鍵 `preInstall`（**不升 `MANIFEST_SCHEMA`**：舊版 exe 的 `read_state` 讀到較新的 schema 會直接報錯，選用鍵舊程式忽略即可）；`pre_install_backup()` 是唯一來源；修剪永遠保留那一筆＋最近 9 筆，`web` 的備份也會修剪（原本只增不減）。重現：update 11 次後 `--restore-backup`，修前殘留 7 條 hook、修後 0 條且與原檔相同。
- 預檢 `_preflight`：settings.json（合法 JSON、最外層物件、沒有 BOM）與 CLAUDE.md（UTF-8、標記成對且只有一組），與 `check` 共用 `checks.settings_error`。重現：CLAUDE.md 是 cp950 時，修前已寫 27 個檔與 7 條 hook 才丟錯，修後 0 個檔。
- 檔案鎖：`fsio.acquire_lock`（Windows `msvcrt.locking`、其他平台 `fcntl.flock`；作業系統層級，程序結束自動釋放）；`atomic_write_bytes` 暫存檔名唯一、`os.replace` 遇 PermissionError 重試。依據開源 tox-dev/filelock（MIT）的做法。重現：3 個程序各 update 8 次，修前 24 次中 11 次 PermissionError、紀錄 9 筆備份但磁碟 8 個檔；修後例外 0。
- `web.sync_mcp`／`remove_mcp` 移除失敗不再丟失「這是本工具加的」的紀錄；`--key`／`--env`／`--key-mode` 格式錯誤的訊息不印值（原本會把金鑰印出來）；verify 多檢查 hook 用的 Python 還在不在、改成只在記憶體編譯（不再寫 `_verify.pyc`）；路徑正規化一致（`~/.claude` 是 junction 時兩種寫法算出同一個 `.claude.json`）；CLAUDE.md 混合換行時區塊外位元組不變、出現兩組標記會擋下；衝突解除後清掉 `.new`；manifest 缺鍵自動補；`local.json` 的 null 當空、POSIX 上設 0600。

**設定視窗與自我更新（`gui.py`、`gui_model.py`、`appdir.py`）**——稽核 GU-01～12
- `find_system_python` 逐行解析（原本用空白切，`C:\Program Files\…` 變成 `C:/Program`，exe 模式下所有 hook 被註冊成壞路徑）。
- local.json 是壞檔時，會寫它的套用不再用空內容整檔蓋掉（原本金鑰無聲消失、畫面顯示成功），改成不寫、回 2、❌。
- 版本比較唯一函式 `appdir.is_newer`：不合法的版本字串（`latest`、`vtest`）不再丟 TypeError。
- 數值驗證唯一來源 `gm.valid_threshold` 等，表單、匯入、寫入共用；只檢查這次動過的欄位。寫 `taskCheck`／`usageThresholdPct` 保留使用者自加的鍵。匯入做型別檢查。
- 工作執行緒不再直接讀 tk 變數；更新後重開帶 `--claude-home`；清舊 exe 共用一份實作；子程序輸出解碼容忍系統碼頁；`test_selfupdate.py` 不再連網。
- 視窗層（`gui.py`）的改動**沒有實際開視窗驗證**：以抽出的純函式測試、ast 守門測試、`--selfcheck` 與審查者的腳本為準。

**hook（`hooks/usage_guard.py`）**——稽核 HK-01～13、TB-14
- 狀態檔寫入：唯一的 `_atomic_write_json`／`_save_json_state`（原子替換、作業系統層級鎖最多等 0.3 秒、鎖內重讀做三方合併、壞檔改名 `.corrupt` 不覆寫）；先輸出提醒再存狀態。重現：8 個程序各 40 次讀改寫，修前留下 10／320 個鍵、讀到壞 JSON 44 次；修後 3 次留下 308／314／317 個鍵、壞 JSON 0 次。usage.json 被別的程序開著時，修前整則 hook 沒有輸出，修後照常提醒。
- Windows 路徑比對不分大小寫（小寫磁碟代號的家目錄原本被當成專案、要求跑 project-init）；stdin 一律當 UTF-8（沒有 `PYTHONUTF8` 時中文路徑原本變亂碼）；跳過系統合成訊息（「You've hit your 5-hour limit」原本觸發語言提醒，健檢途中就誤報了 4 次）；去重改成對話清單（兩場對話交替原本每則都注入）；狀態鍵修剪；`_sub_scan` 容忍寫到一半的行。
- Stop 守門改從檔尾讀對話紀錄：12 份真實紀錄（2.1～164.7 MB）新舊結果相同，合計 6.57 秒 → 0.045 秒。
- 原始碼計數改呼叫 `tools/project-scan.py` 的 `count_code_files`（原本兩邊各一套、結果相反）；背景任務判定與 matcher 加上 Monitor。
- 各事件耗時改前改後差距在 ±11% 內（量測雜訊約 ±10%）。

**工具（`tools/`）**——稽核 TA-01～21、TB-01～18
- `resgate.py`：延後清單讀改寫包在檔案鎖裡、壞檔改名保留。重現：12 個程序同時 defer 連 3 輪，修前剩 10／7／8 筆，修後皆 12 筆。`--project 名稱` 記專案根（原本記成 `cwd\名稱`）；macOS 的記憶體後備走得到（只有 mock 驗證）。
- `procs.py`：列得到 PowerShell 工具開出的程序（實際程序鏈是 claude → cmd.exe → pwsh，原本只認 bash）；父 PID 被重用也判孤兒。
- `cleanup.py`：見上；`--apply --json` 有錯回 1；build 自動產生的 `next-env.d.ts`、`*.tsbuildinfo` 不算珍貴資料。
- `video.py`：兩條取字幕的路共用 `choose_caption`（偏好語言的人工字幕 → 與影片同語系的人工字幕 → 與影片語言一致的自動字幕 → 其他人工字幕）；快取清理只碰本工具命名的資料夾（原本會刪掉快取資料夾底下任何舊子資料夾）；參數錯誤一行說明＋exit 2（`--older-than` 負數原本會把快取刪光）；轉檔先寫 `.part`；無副檔名的本機檔不當 YouTube ID。
- `progress-diff.py` 重寫，見上。0.26.0 的 core.md 瘦身用新工具重驗：`3fc934c^` 的 core.md 對 `3fc934c` 的 core.md＋core-detail.md，103 句整句相同 103、疑似改寫 0、找不到 0。
- `project-scan.py`：重跑保留 `refactorDecision`；Python 匯入解析補 src 版面、腳本資料夾、`__init__` 相對匯入、多行括號（這個 repo 的依賴邊 37 → 51）；入口認 `__main__` 守衛；`.github` 不再被排除；`--max-cycles N` 閘門旗標；索引原子寫入、不合法時 exit 2。`depgraph.py` 的走訪、別名、Tarjan 改成載入 `project-scan.py` 的同一份（**兩支要一起複製**，單獨複製會印說明並 exit 2）。
- `agent-audit.py`：「有過記憶體閘門」「上網前先讀速查」改成看先後順序；模型名統一成家族名。`moduleInventory.py` 遇到非 UTF-8 檔不崩潰、root 不存在 exit 2。

**文件與規則**——稽核 DC-01～22
- README 不再寫死版本號（原寫「目前 0.9.5」）；hook 事件 2 個 → 7 個；自測題數不寫死（原寫九題，實際 11 題）；firecrawl 預設開；skill 數（原寫七個，實際 10 個）；`dispatch-config.json` 不生 `.new`；遷移鏈 0→1→2→3。
- `rules/workflow.md` 新增〈hook 標籤對照〉（20 個標籤）；預設門檻 80→85 的更正；`rules/core.md` 三處小改（＋110 位元組）並同步 `core-detail.md`；固定條款 2 補「前景有時限先 `resgate.py check`，不足就背景跑」；「定期／過長／不夠」寫出判定條件。
- 新文件：`docs/ARCHITECTURE.md`、`docs/PROJECT-INVENTORY.md`、`PROJECT-AUDIT-REPORT.md`、`PROJECT-STATUS.md`。

**CI 與發布**
- 新增 `.github/workflows/tests.yml`：push master、PR、`ci/**` 分支都跑測試（Windows × Python 3.10／3.12／3.14）；`ci/all-os/**` 加跑 ubuntu、macos。
- `release.yml`：action 升到 Node 24 的大版（最近一次發布有 Node.js 20 淘汰警告），第三方 action 釘在 commit SHA；tag 只認 `v主.次.修`；發布前比對 tag 與 `config/VERSION`；權限預設唯讀；少附件就失敗。

**測試**：187 → 486 項。新增 `test_cli.py`（命令列入口，原本覆蓋率 0%）、`test_installer_audit.py`、`test_gui_audit.py`、`test_hooks_audit.py`、`test_tools_runtime.py`、`test_tools_scan.py`、`test_review_fixes.py`、`test_docs_consistency.py`（文件與程式對不對得上）、`test_project_gate.py`（循環依賴 0 組的閘門）。

**這次沒做、記在 `PROJECT-STATUS.md` 的**：四個大檔不拆；`procs`／`resgate`／hook 三份設定讀取沒有合併；macOS／Linux 仍未實機驗證；exe 沒有程式碼簽章；視窗層沒有自動化的畫面測試。

## 0.26.1（2026-11-11，視窗會自動換 exe）

使用者（2026-11-11）聽到「hook 叫這場對話去跑 Stock-web 登記的延後工作、main 沒有跑」後：「修好」。

- **延後工作只提醒、只開跑這個專案登記的**：延後清單（`~/.claude/state/deferred-jobs.json`）是所有專案共用一份，原本【延後工作（hook）】、巡檢提醒帶的延後清單、`resgate.py next` 都不分專案——當天 claude-dev-system 的對話被要求跑 Stock-web 的 #15「11f/11g 腳本 tsc」（由別場代跑會讓它從清單消失，登記它的那場看不到結果）。
  - `tools/resgate.py` 新增 `same_project()`（唯一來源，hook 也用它）：登記的專案路徑與目前資料夾的專案根（往上找 `.git`）相同，或一個在另一個底下（worktree 在主 repo 底下；`--project 名稱` 會被記成 cwd 底下的子路徑）就算同專案；沒記專案的當成是。
  - `resgate.py next` 預設只看目前專案（`--project <路徑>` 指定、`--all` 不分專案）；這個專案沒有就印「另有 N 項屬於其他專案」。`list` 照舊列全部。
  - hook 的提醒只提這個專案的，另有其他專案的項目時加一句「另有 N 項屬於其他專案，不用處理」。
- 驗證：tests/test_hooks.py 新增 1 項（別的專案、worktree、用名稱登記三種）；用暫時的清單實跑 `next`：只有別的專案的項目時不開跑並印說明，兩邊各自只看到自己的；全套結果見 PROGRESS。

## 0.26.0（2026-11-11，視窗會自動換 exe）

使用者（2026-11-11）對三項待決定的事：「1.維持現況 2.照你安排做 3.不換」（1＝免金鑰與金鑰版 MCP 說明重複，不動；2＝全域 CLAUDE.md 瘦身；3＝tavily 金鑰不重新產生），之後「繼續」。

- **全域 CLAUDE.md（`rules/core.md`）瘦身**：25 條裡 11 條偏長的縮短——派 agent 前、隨時可接手、專案自動化、什麼時候問使用者、對話是討論、不確定就查證、先找現成做法、重型工作記憶體閘門、上網查資料、背景任務巡檢、教使用者操作。core.md 只留「什麼情況觸發、必做哪一步、細節看哪裡」；判定條件細節、例子、使用者原話與日期**原文一字未改**搬到新的 `rules/core-detail.md`。
  - 大小：core.md 6,579 → 5,212 字（少 21%）、14,327 → 11,464 位元組；合併進 `~/.claude/CLAUDE.md` 後，新對話載入的全域 CLAUDE.md 6,602 → 5,235 字。
  - 沒有遺漏的證明：`progress-diff.py --old-ref HEAD --git-path rules/core.md --new rules/core.md --new rules/core-detail.md`＝舊版 103 句（≥6 字）、找不到 0。
  - 留在 core.md 的原則（自己定的，依據是 0.21.0 的實測「只在細則檔、沒寫在眼前的規則常被略過」）：每條的觸發條件與硬性動作、hook 會點名的標籤、巡檢排程的固定 prompt（hook 的提醒指到 core.md 這句）。
  - **省多少 token 沒有量出乾淨的數字**：用新對話第一次請求的 context 比，改前 54,343、改後三次是 45,058／49,618／51,032——差異主要來自第一次請求前連上的 MCP 伺服器數不同（改前 13 個，改後 0／8／9 個；每個伺服器的說明與工具清單各佔幾百到幾千字元），不是瘦身。確定的只有上面的字數。
- **agent 中途文字語言提醒：每出現一則新的就再提醒（最多 5 次，同一則不重複）**。0.23.0 是每個 agent 只提醒一次；Stock-web 當天三個 opus agent 的紀錄是「英、提醒、中、英、英」「英、提醒、英、英」——提醒有送到，只改一句又寫回英文（探針用的 haiku 一次就改）。當天 Stock-web 11 個 agent 的中途文字 27 則裡 14 則英文。
- **Stock-web 當天 11 個 agent 的數據（對話 `4fa52886`，opus 7、sonnet 4，`tools/agent-audit.py`）**：補充送達 11／11；讀記憶內文 7／11；上網前先讀 web-quick 4／4；最終報告中文 8／9；commit 後有交代分支 5／7；重型工作有過記憶體閘門 8／8；`git add -A`、stash／reset --hard、整批結束程序都是 0；被守門退回 3 個、3 個都有補交。
  - 兩個 opus 研究型（`a51c3d97`、`a96d7f54`，各跑數小時）：開工時都沒讀記憶，交報告時被守門以「沒有讀任何一條長期記憶的內文」退回；退回後各用 Read 讀了 2、3 條記憶內文才重交（看的是退回之後的工具呼叫，不是報告怎麼寫）。結論：opus 研究型不會照開工補充主動讀記憶，靠守門兜底，但兜得住。
- 驗證：全套 unittest 186 項通過（1 項略過；記憶體閘門第一次等 10 分鐘仍 2.3 GB 沒跑，背景排隊到放行才跑）；update 後 verify 全部通過。

## 0.25.1（2026-11-11，視窗會自動換 exe）

- **agent-audit.py 的「重型工作」只認真的在執行的指令**：原本整段文字比對 `backtest`，`ls scripts/backtest/`、`cat scripts/backtest/x.ts`、`grep … docs/backtest/…` 這類讀檔也算。看 Stock-web 當天 10:35 派的 opus agent 時發現它被算成 11 次重型工作、看起來像沒過閘門，逐條看其實都在讀檔；真正跑測試那次有先過閘門（用的是 0.23.0 新增的 `resgate.py run`）。現在要子指令開頭是執行器（py／node／npx／tsx／npm…）且含重型關鍵字才算，子指令切法共用 hook 的 `_command_segments`。
- 驗證：tests/test_agent_audit.py 新增 1 項（5 條讀檔不算、5 條執行要算）。

## 0.25.0（2026-11-11，視窗會自動換 exe）

使用者（2026-11-11）問「還有甚麼要修或優化的?」，main 建議先做兩項自己系統製造的雜訊：「照你建議做」。

- **【全域系統對照】同一個專案一天最多一次**：原本每升一個次版號，每個專案的下一則提示就被要求對照一次。當天這個 repo 升了 5 個次版號，Stock-web 那場對話的紀錄裡這個提示出現 4 次（0.24.0 那次還沒算）。現在當天已對照過又升版就不注入、也不更新記錄的版本；隔天第一則提示再一次對照「上次對照的版本之後的各版」，不會漏。
- **【背景任務巡檢】排程還在就不再提醒**：0.14.1 為了「排程刪掉後再派要重建」改成每個背景任務各提醒一次，結果排程明明還在也照跳（當天這個 repo 的對話十幾次、Stock-web 8 次）。現在 hook 記住這場對話的巡檢排程：PostToolUse 的 matcher 加 `CronCreate|CronDelete`，建了 prompt 以「巡檢」開頭的排程就記下編號、刪掉就移除；每次 Stop 再用官方欄位 `session_crons`（code.claude.com/docs/en/hooks〈Stop input〉）校正一次（排程過期、對話壓縮後也準）。排程在→不提醒；刪掉後再派→照舊提醒。
- 驗證：tests/test_hooks.py 新增 PatrolReminder 3 項、對照測試加同日與隔日案例；全套與實跑結果見 PROGRESS。

## 0.24.0（2026-11-11，視窗會自動換 exe）

使用者（2026-11-11）：「繼續全部修好，然後Stock-web也有持續在動作，你可以關注看看改的全域優化系統對它的影響如何」。

- **聯網 MCP 工具改成延後載入（看 Stock-web 時發現的最大固定開銷）**：Stock-web 當天那場對話 2 小時 16 分內壓縮 7 次。拆開看：09:19 換成視窗較小的模型後約 16.7 萬 token 就壓縮，而每次壓縮完第一個請求就已經 9.7～11 萬 token。固定開銷裡工具定義 155 KB，其中 firecrawl 20 KB＋firecrawl-key 25 KB 是我們註冊的聯網伺服器——它們的 5 個工具被伺服器標成一開始就載入，其他伺服器（exa、tavily、parallel…）本來就延後。
  - 修法：註冊時加 `"alwaysLoad": false`（`installer/cds/web.py`，改用 `claude mcp add-json`）；update 時會把舊註冊重建一次。依據：code.claude.com/docs/en/mcp〈Defer a server's tools〉「To keep all of a server's tools behind tool search, set "alwaysLoad": false in that server's entry … Requires Claude Code v2.1.287 or later」。低於 2.1.287 或讀不到版本就照舊註冊。
  - 實測（同一個資料夾、同一個模型 sonnet 的新對話，改前 10:03／改後）：第一次請求 68,636 → 54,317 token（少 14,319，約 21%）；工具定義 167 KB → 121 KB。已開著的對話要重開才會生效。
  - `rules/web-sources.md` 原寫「多幾個遠端 MCP 幾乎不花 token」，對被伺服器標成一開始就載入的工具不成立，已更正。
- **agent 壓縮判定補完「模型相同」的情況**：0.23.0 的第二條路（等 compact_boundary 落檔）實跑失敗——等 2 秒也沒落檔，壓縮 2 次都被注入。改成依序三個依據（前提都是有正在跑的 agent）：①payload.model 與主對話不同且等於某個 agent 的模型；②主對話正卡在等工具結果（例如前景 agent）→ 它不可能在壓縮；③比 context 大小——最後一次請求的大小＋之後才寫進紀錄的內容（每 4 字元算 1 token），agent ≥ 主對話 1.1 倍。實跑（主對話與探針都是 haiku）：壓縮 2 次、注入 0 次、主對話壓縮計數沒被加、判定 0.0 秒。中間一版只比「最後一次請求」，第二次壓縮判錯（agent 一次讀好幾段，結果還沒算進任何請求），測試另抓到紀錄尾端讀取範圍 40 萬位元組太小，已加到 200 萬。**背景 agent＋同模型＋主對話沒在等工具時靠③，這個組合沒有實跑。**
- **建議守門不再把敘述句當成提建議**：「會誤建議你開新對話」「hook 會建議開新對話」「不建議改」這類前面緊接「誤、不、會、曾、已、才、沒、未、被、的」的不算；「我會建議…」另外列為提建議。起因：當天 main 的收尾回覆被退回一次。
- **Stock-web 當天的其他觀察（對話 `4fa52886`，UTC 00:11～02:27）**：派 agent 3 次（數據見 0.23.0）；主對話被 Stop 守門退回 0 次；【壓縮後重新開工】注入 7 次（都是主對話自己的壓縮）、【建議開新對話】2 次、【全域系統對照】4 次——後者是因為當天這個 repo 連發 4 個次版號，每升一次次版號 Stock-web 就被要求對照一次。
- main 的失誤（同一類第二次）：`unittest … | tail -4 && git commit && update`，測試有 1 項失敗，管線把 exit code 蓋成 0，照樣 commit 並更新了安裝；3 分鐘內修正並重跑。之後測試與閘門指令一律先把 exit code 存起來再判斷，不接管線後再接 `&&`。
- 驗證：新增測試 McpDefer 1 項、SubagentCompaction 改為 6 項、RecoGuard 加 1 項；全套 182 項通過（1 項略過）。

## 0.23.0（2026-11-11，視窗會自動換 exe）

使用者（2026-11-11）問「還有甚麼要做或優化的嗎?」，main 列 9 項後：「都做，我有重置卷所以不用擔心額度」。第 9 項（新裝置端對端確認）要等使用者在另一台測，其餘 8 項如下。

- **`resgate.py run`（第 1 項）**：`resgate.py run --desc "<工作>" -- <指令>`＝閘門通過才執行、exit code 透傳；不足不執行、登記延後清單。起因：當天 main 把 `resgate.py wait … | tail -3 && unittest` 接了管線，閘門 exit 1（1.9 GB < 3 GB）被蓋成 0，全套測試照跑。core.md、agent-dispatch.md、skill、派工補充都改成優先用 `run`；`wait` 保留但註明後面不可接管線。
- **查證守門不再把 agent 報告當成使用者的提問（第 2 項）**：agent 交回的報告、背景任務完成通知、排程（CronCreate）都會以「使用者訊息」進來。新判定：這一輪若是它們觸發的——還有 agent／workflow 在跑＝中途進度，不查；背景工作都結束＝這則是答案，改用使用者最後親自打的那句當問題。常駐的 shell／monitor 不算「還在等」，避免一個開發伺服器讓守門整場失效。依據：官方 Stop 輸入欄位 `background_tasks`「let hooks distinguish "session is done" from "session is paused waiting for background work to wake it back up"」（code.claude.com/docs/en/hooks〈Stop input〉）。起因：當天 09:32 main 等 3 個 agent 時回一句進度被退回，紀錄裡的「問」是 agent 的報告。
- **`tools/agent-audit.py`（第 3 項）**：`py -3 agent-audit.py <專案路徑> [--session／--latest N／--since] [--detail] [--json]`，一行看一場對話派出的 agent：補充送達、讀記憶內文、上網前先讀 web-quick、報告語言、中途文字英文則數、commit 與分支交代、重型工作與記憶體閘門、`git add -A`／stash／整批結束程序、被守門退回與補交。判定規則匯入 `hooks/usage_guard.py`（`SUB_WEB_TOOL`、`SUB_COMMIT`、`_sub_scan`、`_sub_cjk_ratio`、`sub_memory_read`、`SUB_LANG_MIN_RATIO`），不另寫一份。
  - **更正 0.21.0 的數字**：當時寫 Stock-web 81 個 agent「0／81 讀記憶內文」。工具查出是 **1／81**——有 1 個用 PowerShell `Get-Content …\memory\delete-merged-cloud-branches.md -TotalCount 15` 讀過一條的前 15 行；用 Read 工具讀的是 0。「9 個上網的只有 2 個先讀 web-quick」對得上。
- **Stock-web 恢復派工後的實際數據（第 4 項，對話 `4fa52886`，3 個 agent：opus／high 研究型 1、sonnet／medium 2）**：補充送達 3／3；讀記憶內文 2／3；上網前先讀 web-quick 2／2；最終報告中文 3／3；commit 有交代分支 2／2；重型工作有過記憶體閘門 3／3；被守門退回 1 個並補交。opus 研究型那個讀了 5 條記憶內文、報告附來源。從這批抓到守門兩個問題並修掉：
  - **誤擋**：先 `cd` 到記憶資料夾再用相對檔名讀（`head -c 600 xxx.md`）原本不算讀過；現在認「路徑含 <專案>/memory 且出現實際存在的記憶檔名」。
  - **漏洞**：報告寫「與本工作有關的三條沒有衝突」卻沒讀內文，原本看到「記憶索引」四個字就放行；現在只有明寫「記憶索引已看，無相關」才可免讀。
- **SubagentStop 後備守門實跑通過（第 5 項）**：無頭模式（`claude -p --permission-mode default`）派 agent 交英文報告，agent 紀錄有 `hook_blocking_error SubagentStop`【報告守門】，agent 改寫成中文，主對話收到的是中文版。0.22.0 時這條只有單元測試。
- **Stock-web 專案版派工 skill 已對齊（第 6 項）**：讀過該檔，11/11 的條文已含「派工單寫明工作目錄與 commit 分支、必守規則與相關記憶逐條寫進去，報告的結論／數字／分支由 main 核對」，沒有改。
- **agent 中途文字語言提醒（第 7 項，`subagent_lang_nudge`，PostToolUse）**：agent 在工具呼叫之間寫的說明文字不是使用者的語言時，下一次工具呼叫後提醒一次（同一個 agent 只一次）。實測：探針第 1 句英文→收到提醒→第 2 句改中文。起因：0.22.0 實派 3 個 agent 的中途文字 6 則裡 3 則英文；Stock-web 2026-09-14 使用者原話「這個過程都還是英文，要用繁體中文」。
- **agent 自己壓縮時不再被塞主對話的開工清單（第 8 項）**：anthropics/claude-code#91910（open）——agent 壓縮也會觸發 SessionStart(compact)，payload 不帶 agent 欄位。在這台重現：用 `autoCompactWindow: 100000` 的探針 agent 讀大檔，壓縮 3 次，3 次【壓縮後重新開工】都注入到 agent 裡、主對話壓縮計數被加到 3（滿 3 次會誤建議開新對話）。修法試了兩版：第一版看 `compact_boundary` 有沒有落檔，實測無效——hook 執行當下 boundary 還沒寫進檔（非同步寫入；診斷紀錄顯示 agent 紀錄尾端沒有 boundary）；`prompt_id` 主對話與 agent 共用，也不能用。第二版（現行，`compact_from_subagent`）：payload 的 `model` 是正在壓縮那一方的模型——與主對話最後一則助理訊息的模型不同、且等於某個 180 秒內有寫入的 agent 的模型→判定是 agent 的壓縮，不注入、不計數；模型相同時最多等 2 秒，看 boundary 先落在主對話還是 agent 的紀錄；沒有正在跑的 agent 或判不出來一律照舊注入。**修後重跑同一實驗：agent 壓縮 2 次、注入 0 次、主對話壓縮計數沒有被加，判定花 0.0 秒。「模型相同」那條路只有單元測試，沒有實跑。** 另加診斷開關：`~/.claude/state/hook-debug.on` 存在時把 SessionStart 的 payload 與檔案狀態寫到 `hook-debug.jsonl`（平常不存在、不做事）。
- 驗證：新增測試 AutoTurnGuard 4 項、SubagentLangNudge 3 項、SubagentCompaction 3 項、ResGate run 3 項、agent-audit 6 項；全套結果見 PROGRESS。

## 0.22.0（2026-11-11，視窗會自動換 exe）

使用者（2026-11-11，看完 0.21.0 的「還沒解決的」四項）：「還沒解決的繼續全都做完。」「你的任務本身也可以派給agent，順便測試效果怎麼樣。如果不衝突的話，能並行處理就並行處理加快速度。」

- **交報告守門（`hooks/usage_guard.py` 的 `subagent_report_guard`，PreToolUse／matcher `SubagentHandback`）**：agent 交報告的那一下核對五項——①報告是不是使用者設定的語言 ②有 3 個以上年份／帶單位數字卻沒有任何出處（網址或檔案路徑）③上網查過卻沒讀 web-quick.md ④有記憶索引卻沒讀任何內文、報告也沒寫「記憶索引已看，無相關」 ⑤派工單沒寫分支卻 commit、報告又沒交代分支。不合格用 `permissionDecision: "deny"` 退回並列出要補什麼，同一個 agent 只退一次。開關 `subagentBrief.guard`（預設開）。
  - 攔截點的來源：官方 hooks 文件〈SubagentStop input〉「On Claude Code v2.1.271 or later, a subagent that runs with the SubagentHandback tool delivers its report through that tool before it stops」（SubagentStop 時報告已送達）；anthropics/claude-code#87065、#91910（SubagentStop 會被 agent_type 空字串的內部分支觸發）。
  - **SubagentStop 後備（`subagent_stop_guard`）**：`SubagentHandback` 只在 auto mode、非 fork 才有（tools-reference.md「Provided only in auto mode, to subagents that the Agent tool runs locally other than forks」）。沒用它交報告的 agent 改在 SubagentStop 核對最後一則訊息，`decision: "block"` 退回一次；agent_type 空字串、紀錄檔或 `.meta.json` 不存在的一律放行。**這條後備只有單元測試，沒有在非 auto mode 實跑過。**
- **設定視窗**：「派出的 agent」一列兩個開關（開工補充、交報告守門）。核心區六列（門檻、背景任務巡檢、派出的 agent、記憶體門檻、專案自動化、健康檢查）改用放不下就整組換行的容器：視窗寬 980 時原本右邊被切掉（量測 paf 1054／919、hcf 1335／919、sbf 1014／919），改後 980 與 1280、1920 都不超出。
- **【共用工作目錄】提醒不再誤報**：只在 `git add -A`／`git stash`／`git reset --hard` 真的被當指令執行時才跳，grep／echo／commit 訊息／heredoc 內文／`-c` 字串裡出現不算（改前 10 條不該提醒的案例誤報 8 條，改後 0 條；這場對話當天誤報過 2 次）。
- **專案自動化不再把子資料夾當新專案**：工作目錄在 git 專案的子資料夾時往上找 git 根目錄（當天這個 repo 的對話 cd 到 `installer/` 後被要求跑 `cds-project-init`）。
- **派工補充的分支條文改成與守門一致**：派工單叫 commit 卻沒寫分支→照做，但報告開頭寫明 commit hash、分支、工作目錄；派工單沒叫 commit 就不 commit。
- **README 新小節「agent 開工補充與交報告守門：版本需求與已知限制」**：SubagentStart 事件 2.0.43、hook payload 的 agent_id／agent_type 2.1.69、SubagentHandback 2.1.271（每個版本號附 changelog 原句）；低於這些版本只會漏擋、不會壞，所以 `compat.json` 的最低版本不動。
- **實派驗證（這場對話，hook 全開，派工單都沒寫語言、記憶、上網規則）**：
  - 3 個做實際工作的 agent（sonnet；上面 README、視窗版面、提醒誤報三項就是它們做的）：補充送達 3／3；讀相關記憶內文 3／3（0.21.0 前 Stock-web 是 0／81）；有上網的 1 個先讀了 web-quick.md（之前 2／9）；最終報告中文 3／3；commit 的分支與 hash 都有交代 3／3；2 個要跑全套測試的都先過記憶體閘門、不足就沒跑並登記延後（當時 Stock-web 另一場對話的回測佔用，可用 1.8～2.5 GB）。守門 0 次退回（都合格）。中途文字仍有英文（6 則裡 3 則），只有最終報告全是中文。
  - 1 個故意違規的探針（haiku，被要求交英文報告、不讀記憶）：第一次交報告被守門擋下並列出 2 項，讀了 2 條記憶、改成中文重交，第二次放行。
  - main 核對：版本號逐條對回 changelog 與 tools-reference.md 原文；版面看了 980 寬的實際截圖並另外量測；提醒誤報讀了 diff。
- 已知、沒處理：anthropics/claude-code#91910（open）——subagent 自己壓縮對話時，SessionStart(compact) 的 payload 不帶 agent 欄位，我們的「壓縮後重新開工」清單可能被注入到 agent；payload 分不出來，先記在 PROGRESS。
- 驗證：新增測試 SubagentReportGuard 10 項、設定視窗 1 項、提醒誤報 1 項、專案根目錄 1 項；全套 unittest 結果見 PROGRESS。

## 0.21.0（2026-11-11，視窗會自動換 exe）

使用者（2026-11-11）：「我現在有發現一個問題，在Stock-web有發生過……它派出去的agent常常都不會遵守該專案裡的規則與長期記憶等等，還有連全域優化系統的規則它也不不遵守，不知道是不遵守還是不會看，你幫我確認看看。」

查證（Stock-web 對話 `02c8fbcc` 的 81 份 agent 對話紀錄、官方文件 code.claude.com/docs/en/sub-agents 與 /hooks、這場對話實派一個探測 agent）：
- agent **看得到** 全域與專案 CLAUDE.md、AGENTS.md、MEMORY.md 索引（81／81 的紀錄都有；探測 agent 逐字抄得出）。
- agent **拿不到**：回覆語言設定（0／81 有）、記憶檔內文（0／81 去讀）、UserPromptSubmit 與 Stop hook 的守門（紀錄裡只有 PostToolUse）；工作目錄繼承主對話當下位置（11/10 有 agent 因此 commit 到 `claude/edgeone-trial` 部署分支，派工單沒寫分支；這次探測 agent 也繼承到主對話剛 cd 過去的資料夾）。
- 寫進派工單的規則幾乎都照做（「繁體中文」81 份都寫，最終報告都是中文；resgate 28 份有寫 28 份有跑）；只在 CLAUDE.md 的常被略過（上網前先讀 web-quick.md：9 個上網的只有 2 個讀）。

- **新 hook 事件 SubagentStart（`hooks/usage_guard.py` 的 `subagent_brief`）**：agent 開工時自動補上回覆語言、工作目錄與分支（分支不對或派工單沒寫就不 commit、改交 patch）、記憶內文路徑（有關的先讀）、五項自我核對清單。Explore、Plan 等唯讀 agent 只補語言。開關 `dispatch-config.json` 的 `subagentBrief.enabled`（預設開，專案設定優先）。做法來源：官方 hooks 文件「SubagentStart hooks can't block subagent creation, but they can inject context into the subagent」。
- **安裝器**：`HOOK_SPECS` 加 SubagentStart；update 會寫進 settings.json。
- **派工規則**：`agent-dispatch.md` 固定條款加第 4 條（寫明工作目錄與 commit 分支）與新節〈agent 開工時實際拿到什麼〉；core.md 與 skill `cds-agent-dispatch` 同步——一定要守的規則與相關記憶逐條寫進派工說明、agent 的結論由 main 核對後才轉給使用者。
- 沒做：SubagentStop 守門（退回不合規的 agent 報告）。官方支援，但這次的紀錄沒有量到能用程式判定的違規樣式，先不加。
- 驗證：tests/test_hooks.py 新增 SubagentBrief 4 項；unittest 全過；本機 update 後實派 agent 確認注入內容有到（見 PROGRESS）。

## 0.20.0（2026-11-11，視窗會自動換 exe）

使用者（2026-11-11，問到這台 dispatch-config.json 缺 0.12.0 起的健康檢查鍵）：「甚麼意思?所以我是白設定了嗎?」→ 確認門檻 95／99 有生效、缺的鍵用內建預設 → 「好，補到設定視窗」。

- **設定視窗「專案自動化」加健康檢查欄位**：盤點過期檔數、CLAUDE.md 行數／KB、交接紀錄行數／KB、壓縮幾次建議開新對話（0＝不檢查），以及「全域升版後提示專案對照」「提醒建驗證 skill」兩個開關。設定檔沒有這些鍵時顯示內建預設，不會誤報有變更。
- **修正：視窗存「專案自動化」會刪掉其他鍵**：`write_project_auto` 原本整段重寫 `projectAutomation` 只留 4 個鍵，`bigFileExceptions`、健康檢查門檻等都會消失；改成只改視窗管的鍵、其他保留。
- **唯一來源守門**：新測試比對視窗預設（`gui_model.DEFAULT_PROJECT_AUTO`）、hook 內建預設（`usage_guard._pa_config`）、出廠 `config/dispatch-config.json` 三處數值相同。
- 驗證：tests/test_gui_model.py 新增 2 項；實際建出視窗確認新欄位讀到 20／180／20／600／100／3，未改時 diff 為空，改 CLAUDE.md 上限 250 與關驗證 skill 後 diff 正確。

## 0.19.0（2026-11-10，視窗會自動換 exe）
- **hooks/usage_guard.py 建議守門（Stop）**：回覆提出建議／方案（「我的建議」「我建議」「方案 1」「要照這個做嗎」等）卻沒有逐項標「已查證／未查證」→ 退回一次（core.md「先找現成做法」：每項建議標明已查證或未查證）。起因：Stock-web 11/10 main 列 6 種「沒測過的方法」全憑印象；使用者：「你要照著規則與長期記憶來辦事阿，不然那些規則是說假的是不是」。
- **查證守門跳過條件收緊**：「〔不含待查證事實〕」只給純概念或自己算的數字；回覆有年份或引用研究／論文／報告結論時不算數，照樣要「來源」段（同日 main 在含研究結論的回覆末尾加這行跳過守門）。
- 驗證：tests/test_hooks.py 新增 RecoGuard 2 項；unittest 全過。

## 0.18.1（2026-11-09，視窗會自動換 exe）

- **修正 0.18.0**：CHANGELOG 寫了「全域對照 hook 提示同步」，但 `hooks/usage_guard.py` 那次實際沒改到（編輯失敗未察覺）。這版真的改：原「動到程式行為、系統排程或要花大額度的先問一次」→「動到程式行為或系統排程的，先上網查證最佳做法後直接做並附來源；只有不可逆、碰帳號或付款的先問一次」。
- 驗證：unittest 全過；本機 update 後 verify 全 ✅；安裝副本 hook 內出現新字樣。

## 0.18.0（2026-11-09，視窗會自動換 exe）

使用者（同日 Stock-web）：「之後遇到不確定需決定的事，都上網查詢與查證，你不要自己在那邊瞎定，有最佳解法就以你查證的最佳方法來做，不用問我。我要的是你之後都把網路上各方強者做出來的融入成我們自己的，所以不要動不動就問我，也不要你自己盲目過度自信決定，以網路上多方詳細查證後的最佳解來做決定。這部分也要加入規則、長期記憶、全域優化系統。」

- **hooks/usage_guard.py 全域對照提示同步**：原「動到程式行為、系統排程或要花大額度的先問一次」改成「先上網查證最佳做法後直接做並附來源；只有不可逆、碰帳號或付款的先問」。
- **core.md「什麼時候問使用者」改成三種**：不可逆、碰帳號或付款（含會產生費用的外部呼叫）、需求本身有兩種讀法；拿掉「會花大額度」。**不確定的技術決定（方法、架構、門檻、參數、工具、取捨）不問使用者、也不自己憑感覺定：上網與 GitHub 多方查證，照最佳解做，回報附來源。**
- 驗證：unittest 全過；本機 update 後 verify 全 ✅。

## 0.17.2（2026-11-09，視窗會自動換 exe）

使用者（同日 Stock-web）：「你剛剛說的所有方案有沒有你自己在那邊亂加的限制?我發現你也很愛在那邊亂加沒必要的限制，你建議的方法及方向確定全都上網查證過了嗎? 這兩件事也要加到規則與長期記憶，還有全域優化系統」。

- **core.md「先找現成做法」再補**：提出任何建議、方法或方向時逐項標明「已查證（附來源）／未查證」，未查證的列在回覆並先補查，不可把沒核對的摘要或推測當成已確認（起因：把 DeepWiki 的 AI 摘要當事實，讀原始碼才發現不同）。「限制要標來源、沒實證就拿掉」0.17.1 已加。
- 驗證：unittest 全過；本機 update 後 verify 全 ✅。

## 0.17.1（2026-11-09，視窗會自動換 exe）

使用者（同日 Stock-web）：「你再更多次多方詳細上網查詢及github下更多英文關鍵字搜尋……不如先多花時間查證確定好，再一次做完。」「我發現你也很愛在那邊亂加沒必要的限制」。

- **core.md「先找現成做法」補兩點**：大改動前多輪查證（含讀開源專案原始碼本身，不只看 AI 摘要，起因：DeepWiki 摘要說 daily_stock_analysis 的追問判斷是另一套機制，讀原始碼才發現它也是正規表示式＋明確狀態），確定後一次做完；方案裡每個限制與數字標明有來源或自己加的，沒實證的拿掉或交給驗收數據決定。
- 驗證：unittest 全過；本機 update 後 verify 全 ✅。

## 0.17.0（2026-11-09，視窗會自動換 exe）

使用者（2026-11-09 Stock-web，AI 問答修了幾週仍一直出錯後）：「我覺得你從以前到現在為止，根本都沒有真正修好過，只是在應付，把表面做好而已……你去多上網查詢，還有github上多用多個英文關鍵字搜尋，看看別人是怎麼做的……不會就去上網及github上去看看別的大神都是怎麼做的並學習過來使用，你不要再自己瞎忙搞一堆你自以為是對的方面的事，直接去看別人怎麼做的，現成採用過來不是又快成效又好嗎?」並要求「之後不論做哪種類型，都用這種方式……也把這點加入到全域優化系統」。

- **core.md 新規則「先找現成做法，不憑自己硬做」**：任何類型工作動手設計前先上網與 GitHub 用多組英文關鍵字查成熟做法，能採用就採用（守零花費、授權限制），自己設計只在找不到現成做法時；同一問題修 2 次仍不好＝方法錯，停下改查現成做法；回報寫明參考來源與採用內容。起因：Stock-web AI 問答一直用自寫的關鍵字規則猜題型、逐題補洞，查了才發現業界（LangChain／LlamaIndex 追問改寫、FinAI Data Assistant 函式呼叫路由、CIFQA 計算與理解分離、Bloomberg EvidenT 只用驗證過的資料回答）早有成熟做法。
- 驗證：`python -m unittest discover -s tests` 全過；本機 `update` 後 `verify` 全 ✅，全域 CLAUDE.md 標記區塊出現新條文。

## 0.16.2（2026-11-09，視窗會自動換 exe）

使用者看過 0.16.0 G 項的檢查（「只要回覆裡出現任何 .md、.json 檔名就算有來源」是漏洞）後同意收緊：「改」。

- **查證守門：工作文件與設定檔不算數字的出處**：0.16.0 起回覆裡只要有任一 `xxx.md`／`.json` 檔名就放行，順口一句「已更新 PROGRESS.md」就能讓憑印象的數字溜過。改成 CLAUDE.md、AGENTS.md、PROGRESS.md、PROGRESS-ARCHIVE.md、HANDOFF.md、TODO.md、README.md、CHANGELOG.md、SKILL.md、MEMORY.md、package.json、tsconfig.json、settings.json、dispatch-config.json、project-scan.json 等不算（`SG_LOCAL_GENERIC`）；回測報告、快取、腳本輸出等其他本機路徑照舊放行，Stock-web 引用 `docs/backtest/…md` 不受影響。原本提議的「檔名要在『來源』段附近」沒做：回覆有「來源」二字本來就直接放行，這條加了反而會擋掉 Stock-web 沒寫「來源」二字的正常引用。
- 驗證：舊程式對「已更新 PROGRESS.md」「見 docs/progress.md」「改了 package.json」都放行、新程式退回；「數字見 docs/backtest/a.md」新舊都放行。test_hooks 加這幾個正反例。

## 0.16.1（2026-11-09，視窗會自動換 exe）

- **v0.16.0 的 Release 沒建出來**：GitHub Actions 單元測試 1 項失敗（Cleanup：已合併的 worktree 被判成「沒登記成 git worktree 的資料夾」，Release 因此沒有 exe）。根因：`cleanup.py` 用字串比對 git 回的路徑（長檔名 `C:/Users/runneradmin/…`）和走訪到的路徑（runner 的暫存是 8.3 短檔名 `RUNNER~1`），同一個資料夾比不起來。改用 realpath 後再比對；測試改成故意用短檔名的暫存資料夾，這台用舊程式重現同一個失敗、新程式通過。0.16.0 的功能內容不變（見下一段），請以 0.16.1 為準。

## 0.16.0（2026-11-09，視窗會自動換 exe）

使用者（2026-11-09 Stock-web 對話）看過改進清單後：「二、適合改進到全域系統 claude-dev-system 的 A~I全都做，其中E的部分你先具體跟我談你的上限與門檻要怎麼設，我再決定。」E 談完後：「等 10 分鐘還不夠就不跑：直接回報「記憶體不足、沒有執行」，由我決定之後再跑。不會卡住，也不會硬跑出問題，只是那個工作會延後。我選這個，但要寫清楚規則當有其他agent完成時，要確認記憶體是否足夠了，並開始跑「記憶體不足、沒有執行」的任務。然後先設固定 3GB就好，提醒就不用了，記憶體門檻要用成視窗可更改的。」

- **A. project-scan 把 worktree 算進盤點**（11/8 Stock-web「被引用最多」出現 `.claude/worktrees/agent-xxx/scripts/eval/types.ts：被 104 個檔引用`，跑了約 5 分鐘）。根因三個：①`ts_graph` 呼叫 `depgraph.build_graph` 時 depgraph 自己 `os.walk` 整個 root，只排除 `__tests__`、`node_modules`，project-scan 的 EXCLUDE_DIRS／.gitignore 判斷完全沒用到——worktree 1,834 檔、`.next` 837 檔都算進依賴圖；②Windows 的 `os.walk` 會走進 junction（`os.path.islink` 對 junction 回 False，Python 3.14 實測），名字不在排除清單的連結都會被跟隨；③別名寫死 `@/`→root，Next.js 的 `"@/*": ["./src/*"]` 解析不到，Stock-web src/ 底下所有 `@/` 引用都沒算。改法：depgraph 收呼叫端給的檔案清單與內容（不再自己遍歷），走訪跳過目錄連結與巢狀 checkout（子資料夾有 `.git` 檔或資料夾），別名讀 tsconfig／jsconfig 的 `paths`（JSONC）。慢的原因：防毒即時掃描讓每次 `open()` 約 3 ms，原本每個檔雜湊、數行、depgraph 各開一次（冷啟動 12,156 次 open 佔 48 秒裡的 36 秒），每條邊再兩次 `Path.resolve`；改成每檔只讀一次、路徑用字串處理，`--check` 大小與修改時間相同就不重算雜湊。Stock-web 實測：舊版 9.2 秒（熱）／48 秒（冷）→ 新版 1.8 秒；`--check` 0.6 秒。結果：被引用最多變成 `src/lib/data/types.ts` 266、`src/lib/ai/siteRating.ts` 247（原本前三名都是 worktree 副本），依賴邊 8,768→10,027。
- **B. 健康檢查讀到過期盤點**（11/8～11/9 一直報「scripts/backtest/exitStrategy.ts（6588 行 > 800）」，實際已拆成 26 行）：報大檔前比對實際行數，檔案不在或已不超標就不報，還超標的報「現在 N 行」。
- **C. 巡檢看不到 agent 留下的系統程序**（11/8 `until [ $(grep -c "FULL" …run-s1.log) -ge 13 ] … do sleep 10; done` 與 tail.exe 從 21:02 空轉到隔天）：新工具 `tools/procs.py`（Windows 用 Toolhelp32／NtQueryInformationProcess，一次約 20 ms；其他系統用 ps）列出這場對話（CLAUDE_PID）底下工具殼開出、跑超過 `procCheck.minMinutes`（60）分鐘的程序與子程序，只留真正的指令；上層已不在的工具殼也列。hook 每 `procCheck.everyMinutes`（10）分鐘最多查一次，新 PID 才注入【殘留程序（hook）】，只提醒、不自動結束。巡檢固定 prompt 加「跑 procs.py」。
- **D. 派工範本三條固定條款**（rules/agent-dispatch.md、skill cds-agent-dispatch）：①交報告前結束自己開的背景程序（含 until／tail 迴圈、回測、伺服器）②重型程序開跑前過記憶體閘門（門檻只讀 config）③暫存檔用自己的子資料夾（11/8 共用 scratchpad 被別的 agent 覆蓋 head.md／tail.md；這次改 repo 時也在共用 scratchpad 撞到別人的 re.py，`import re` 直接失敗）。
- **E. 重型工作記憶體閘門＋延後清單**：設定唯一來源 `dispatch-config.json` 的 `resourceGate`（`minFreeMemGB` 3、`waitMinutes` 10、`pollSeconds` 60）；新工具 `tools/resgate.py`：`wait` 不足每 60 秒看一次、最多 10 分鐘（最後一次檢查留 15 秒，不被 Bash 10 分鐘上限砍掉），仍不足不跑、印「記憶體不足、沒有執行」並登記延後清單 `<CLAUDE_HOME>/state/deferred-jobs.json`（專案、工作、怎麼重跑、登記時間）；`next`／`done`／`list`。主對話規則：有 agent／背景任務完成先 `resgate.py next`，夠就依登記順序開跑、跑一個再查一次（core.md 一句、agent-dispatch.md 細則、巡檢 prompt 加「檢查延後清單」）；hook 在清單有項目且記憶體夠時注入【延後工作（hook）】，派背景任務的巡檢提醒也帶清單項數。沒有「同時 N 個重型」的提醒。設定視窗「核心」區加「重型工作記憶體門檻（GB）」（1～32，存回 config，匯出／匯入同一個檢查）。
- **F. 安全清理工具 `tools/cleanup.py`**（11/8 Stock-web 一次清出約 14 GB；刪 worktree 前有 12 個 .cache 子目錄 junction 指向主目錄資料）：預設只列清單與可省空間，`--apply` 才刪。worktree 只刪沒有未提交變更、分支內容已在主分支的（SHA 祖先 → `git merge-tree` 內容比對，`git pull --rebase` 改寫 SHA 也認得 → 舊 git 才用 `git cherry`；判不出保留），先只拆目錄連結再 `git worktree remove`（不加 --force），分支預設保留；對話暫存保留目前對話與 24 小時內動過的；npm cache 用 `npm cache clean --force`；專案 `.next` 等可重建快取（不含 `.cache`）。刪除一律不跟隨連結，鎖住的檔照實列出不重試。workflow.md〈磁碟清理〉寫明何時用。
- **G. 查證守門誤擋本機資料數字**（11/8～11/9 Stock-web 數字全來自本機回測報告仍被退回 3 次）：回覆有本機路徑（docs/、.cache/、scripts/、data/、reports/… 或 .md／.json／.csv／.log 檔名）或標「本站資料／本機報告」就算有來源；只提資料夾名、網域、版本號仍退回。
- **H. 全域 git 規則：有 merge commit 不 rebase**（11/8 Stock-web：rebase 把多個 merge 拆成直線、卡衝突、分支 SHA 全變，看起來像沒合併）：core.md 一句、workflow.md〈推送前同步〉（判定 `git log --merges @{u}..HEAD`）、agent-dispatch.md。【全域系統對照】會點名專案 CLAUDE.md、AGENTS.md、`.claude/skills/*/SKILL.md`、`docs/claude-rules/*.md` 裡寫死 `git pull --rebase` 的檔案與行號（Stock-web 實測抓到 progress-handoff、push-gate-deploy 兩個 skill）。
- **I. Claude 對話暫存自動提醒**（11/8 `%LOCALAPPDATA%\Temp\claude` 3.8 GB）：開工 hook 每天最多量一次（0.5 秒內、超過門檻就停），超過 `cleanup.claudeTempWarnGB`（2 GB）每 `remindDays`（7）天最多提醒一次可跑 `cleanup.py --only temp`；只提醒不刪。
- **hook 效能**（同一台、同條件各跑 11 次）：PostToolUse 中位數 129→133 ms（+4 ms；每 10 分鐘那一次要查程序 +約 40 ms）；UserPromptSubmit 中位數 147→152 ms（+5 ms；每天第一次要量對話暫存，那一次 319→687 ms）。狀態沒變不寫檔。
- 測試：test_tools 加 ProjectScanWorktrees（巢狀 worktree、目錄 junction、tsconfig 別名、mtime 捷徑、JSONC）、Cleanup（已合併／rebase 後 SHA 不同／未合併／有未提交／junction 不被跟隨主資料不受影響／對話暫存）、ResGate、Procs；test_hooks 加本機資料來源（含反例）、過期大檔、pull --rebase 點名、SessionUpkeep（殘留程序、延後工作、對話暫存）；test_gui_model 加記憶體門檻。

## 0.15.1（2026-11-07）

使用者貼另一台 11/5 的自我測試結果「❌ 自我測試 9/11 題通過」：pwsh「預期 ^mcp__mslearn__ 沒有出現」、docs「預期 ^mcp__context7__／^mcp__deepwiki__ 沒有出現」，三題的回答都含來源與查證過程。

- **自我測試改判「有沒有查一手來源」，不寫死工具**：這台重現 docs 失敗，看報告是模型直接整頁抓 requests 官方文件（parallel web_fetch）、用 GitHub API 與 raw 檔確認 `yt_dlp/extractor/bilibili.py`，答案正確且逐字引用——判失敗的是測試本身。pwsh 這台重跑通過、另一台失敗，同樣是時好時壞。pwsh 改為 mslearn 或 learn.microsoft.com；docs 改為 context7 或 requests 官方文件頁、deepwiki 或 GitHub API／raw。只搜尋、沒抓一手來源仍判失敗（測試涵蓋）。改完兩題實際重跑都通過。
- **規則同步**（web-quick、web-sources）：context7／mslearn 也可直接整頁抓該官方文件頁；repo 裡「哪個檔案、哪一行、目前內容」以 GitHub 本身為準（API／raw），deepwiki 是 AI 生成摘要，適合問架構。
- **`selftest --only` 收逗號**：使用者用 `--only pwsh,docs` 被回「沒有這些題目」；原本只能 `--only pwsh --only docs`。
- 測試：test_selftest 加逗號與一手來源判定。

## 0.15.0（2026-11-07，視窗會自動換 exe）

使用者 11/4：「所有環境安裝的部分可不可以都用成點按鈕就直接安裝，不用再去網頁自己載、自己裝，裝的版本就挑穩定又最新的版本」「我覺得Deno與Node兩個都裝可以嗎?」→「你說的都可以」。11/7：「週用量更新了，可以繼續做了…把待辦與問題都修好。」

- **環境區全部一鍵安裝**：新增 Python（winget `Python.Python.3.14`：winget 上最新正式版 3.14.10，新裝置實測 faster-whisper 1.2.1 可用，ctranslate2 4.8.5 有 Windows cp314 套件）、Git（`Git.Git`）、Node.js（`OpenJS.NodeJS.LTS`，LTS 線不用 Current）、Claude Code（官方原生安裝 stable 通道，不用 winget：官方「WinGet installations do not auto-update」；stable＝「typically about one week old, skipping releases with major regressions」）。按鈕文字、安裝指令、確認訊息各集中一張表（`INSTALL_ACTIONS`／`INSTALL_LABELS`／`INSTALL_CONFIRM`），`install_button` 決定放什麼按鈕；需要 winget 卻沒有時退回開下載頁。
- **Deno、Node 分兩列各有按鈕**：原本找到 Deno 就算通過，Node 不會出現按鈕。最低版本只放 `config/video.json` 的 `jsRuntimeMin`（Deno 2.3.0、Node 22.0.0，yt-dlp wiki/EJS），安裝器與 `tools/video.py` 都讀它；`tools/video.py` 沒有 Deno 時只在 node 版本夠才指定 node（原本只看有沒有 node）。
- **hook 的「盤點過期」計數與 project-scan 同一套 .gitignore 判斷**：`_count_newer` 直接載入同一份安裝裡 tools/project-scan.py 的 `git_ignored`（唯一來源）。原本被排除的檔照算，Stock-web 436 個評測輸出會讓「改過 >20 檔」提早觸發。Stock-web 實測 0.1 秒。
- **發版衛生**：repo CLAUDE.md 加「多場對話會同時改這個 repo，VERSION 已打過 tag 就要往上加」；新測試 `tests/test_release_hygiene.py`：已發布版本之後又有改到發布內容的 commit 就失敗（加入時當場抓到下面這筆）。
- **併入：11/4 18:32 誤標 0.14.2、沒進任何 Release 的修正**（AI-Search&Fetch 提交 `95c184c`，比 v0.14.2 tag 晚 5 分鐘，其他裝置看版本相同就拿不到）：
  - **project-scan 把 .gitignore 排除的檔案也算進去**（AI-Search&Fetch 實測：`--check` 32 筆裡 7 筆是 `.wrangler/` 與 `.dev.vars`，本機跑過服務就變動，「改過 >20 檔要重跑盤點」提早觸發）。git 專案改用 `git ls-files --others --ignored --exclude-standard --directory` 判斷（巢狀 .gitignore、全域排除、否定規則都算）；不是 git 專案或 git 不能用就照舊。索引裡已有的這類檔案下次 `--check` 會列為刪除，重跑盤點後消失。
  - 測試：test_tools 的 ProjectScanGitignore：被忽略的檔與資料夾不列入、已追蹤檔照列、否定規則照算、非 git 專案照舊。

## 0.14.2（2026-11-04，視窗會自動換 exe）

使用者在全新裝置實測：「node沒有給下載按鈕，claude in chrome要我自己在/chrome開啟才能勾選，faster-whisper第一次安裝失敗，後面關掉重開才成功。」

- **faster-whisper 第一次失敗（expected str, bytes or os.PathLike object, not NoneType）**：系統 Python 路徑 `PY` 只在開窗時找一次，程序的 PATH 也是啟動時那份；視窗開著才裝的 Python 在關掉重開前都是 None，直接傳給 subprocess（`install_action('faster_whisper', None)` 重現同一句錯誤）。同一根因也影響視窗開著才裝的 Claude Code、ffmpeg。改成重新整理、安裝、套用、更新前都從登錄檔補回 PATH（`refresh_path`，原有順序不動）並重找 Python（`_ensure_python`）；真的沒有 Python 時顯示白話說明。
- **Claude in Chrome 要先 /chrome 才能勾**：`chrome_default_enabled` 在 ~/.claude.json 存在但還沒有 `claudeInChromeDefaultEnabled` 時也回 None，勾選框被鎖住，還顯示「找不到 ~/.claude.json」。改成沒有鍵或還沒有檔都算「還沒開」可以勾；只有檔案壞掉才鎖。只含這個鍵的新檔，Claude Code 啟動後會保留（CLAUDE_CONFIG_DIR 暫存目錄實測）。原本的測試把這個行為寫成預期，一併更正。
- **② native host 查錯機碼（從 0.8.0 就錯）**：查的是 Claude Desktop 的 `com.anthropic.claude_browser_extension`，官方文件寫 Claude Code 是 `com.anthropic.claude_code_browser_extension`；裝了 Desktop 的機器會誤判通過，只裝 Claude Code 的永遠 ❌。改查正確機碼並確認設定檔存在。❌ 時視窗說明不用手動處理：官方「The first time you enable Chrome integration, Claude Code installs a native messaging host configuration file」，登記後重開 Chrome。
- **JS runtime 沒有安裝按鈕、也認不得 Deno**：環境列文字寫「node／deno」但只檢查 node。加 `video.js_runtime`（唯一來源，檢查 yt-dlp 最低版本 Deno ≥2.3、node ≥22），環境列與 verify 共用；按鈕裝 Deno 不裝 Node：yt-dlp wiki/EJS「Deno (recommended) | Enabled by default」，Node 要另外啟用。
- README 第 6、8 步同步。測試：test_gui_model NewDeviceFlow 6 個。尚未在全新裝置端對端驗證（要等使用者下一次新裝置測試）。

## 0.14.1（2026-11-04）

- **背景任務巡檢提醒漏兩種情況**（使用者：「全域15分鐘的巡查呢？」——Stock-web 指令裡多餘的 `cat` 卡 34 分鐘，要使用者問「還在跑嗎？」才發現）。根因兩個：①指令逾時被自動移到背景時 tool_input 沒有 run_in_background，只看輸入抓不到，改連工具結果的 backgroundTaskId／「moved to the background (ID: …)」一起看；②提醒一場對話只一次，巡檢排程全部結束刪掉後再派任務就沒提醒，改成有任務 ID 就每個任務各一次（提醒句是「先 CronList，沒有才建」，不會重複建）。測試：ToolReminders 加 test_background_task_auto_moved_and_each_task。

## 0.14.0（2026-11-04）

使用者：「還有沒有甚麼可能會遺漏的要改進程自動化?」→ 逐條對照全域規則，列出五條只靠 Claude 記得的 → 「這五項都做」。全部做在既有的 usage_guard hook（PostToolUse 本來就掛在 Bash／PowerShell／Agent／Task／Edit／Write／NotebookEdit／Workflow），不改 settings.json；同一場對話同一件事只提醒一次。

- **改到安裝副本**（Edit／Write／NotebookEdit 的路徑在 `~/.claude/claude-dev-system/` 的 rules、tools、hooks、CHANGELOG，或本工具裝的 skills）：提醒改 repo 再 update、副本改回。起因：Stock-web 11/3 直接改副本，update 之後都裝不上。config/ 不算（dispatch-config.json 本來就給使用者改）。
- **背景任務巡檢**（派 Agent／Task／Workflow，或 Bash／PowerShell run_in_background）：taskCheck.enabled 時提醒先 CronList、沒有就 CronCreate。起因：這場對話（claude-dev-system 0.13.0 發布時）我自己派了背景指令也沒建。
- **波及範圍**（改到盤點索引 mostDepended 裡被 ≥3 個檔引用的檔）：提醒 cds-blast-radius。索引依修改時間快取，不每次解析大檔。
- **共用工作目錄 git**（git add -A／--all／.、git stash（list／show 除外）、reset --hard、clean -f、checkout -- .）：提醒改用 `git add <自己的檔>`、`git commit -- <路徑>`。
- **驗證 skill**（健康檢查）：有畫面或可啟動服務、但 `.claude/skills/` 沒有 *verify* skill → 提醒 cds-verify-app。`projectAutomation.verifySkill` 可關。
- **讀不到用量時其他提醒全被跳過**（端對端測試發現）：usage_guard 讀用量失敗（離線、憑證過期）原本直接 return，同一次的專案自動化、健康檢查、全域對照、工具後提醒全部沒注入；改成沿用上次用量繼續。
- core.md 加一條：看到這些 hook 提醒照做。測試：test_hooks ToolReminders 5 個（觸發、不觸發、只一次、可關）。

## 0.13.1（2026-11-04）

- **project-scan 大檔檢查漏掉腳本**（使用者：「Stock-web 跑重整時，有把 exitStrategy.ts 這類大檔照重整流程拆開了嗎?」）。查證：沒有拆，scripts/backtest/exitStrategy.ts 仍 6,588 行；但 Stock-web 盤點寫「超過 800 行的原始碼 0 個」。根因：project-scan 把 scripts/、tools/ 底下歸成「腳本」，「最大的檔」與 big-file 問題只算「原始碼」，0.12.0 在 cds-modularize 寫的「行數閘門預設涵蓋研究／回測腳本」因此從盤點端就看不到。改成腳本也算（標「（腳本）」），測試檔仍不算。用新版掃 Stock-web：5 個超過 800 行，全是腳本（exitStrategy.ts 6,588、register.tsx 866、weeklyGoliveCore.ts 839、histRetest.ts 832、simRulesSnapshot.ts 812）。既有專案下次重跑盤點才會出現。
- **行數上限自動提醒**（使用者：「行數閘門範圍…這個功能現在有了嗎?開新對話或壓縮對話會自動跑嗎?」——查證：沒有，0.12.0 只是 cds-modularize 裡的文字，只有跑重整時才讀到）：健康檢查 hook（新對話每天一次、壓縮後每次）讀盤點索引，超過上限又不在例外清單的檔提醒排進待辦拆檔（拆檔本身要使用者同意）；索引是舊版（version < 2，沒算腳本）就要求重跑盤點。例外清單唯一來源：專案 `.claude/dispatch-config.json` 的 `projectAutomation.bigFileExceptions`（檔案→原因，原因空白不算）；cds-modularize 同步寫明。project-scan 索引 version 1→2。
- 測試：test_tools 的 ProjectScan 加 scripts/backtest/exitStrategy.ts 1,000 行必須列為 big-file。；test_hooks 加舊版索引／例外清單情境。

## 0.13.0（2026-11-04）

使用者：「我在 Stock-web 開新對話並叫他根據全域規則去做優化，只是第一次對話時他沒有像你說的會主動提出，要我詢問後才會，為什麼?」。查證（Stock-web 對話 e29ffd20）：新對話 2026-11-03 23:30 開始，0.12.0 hook 23:47 才裝上，當時健康檢查還不存在；而且 Stock-web 已有 CLAUDE.md 與盤點索引，走「③已有索引」分支，hook 本來就什麼都不注入，只靠 Claude 記得規則——它只回答了使用者問的進度，使用者再問「你看看全域規則與設定，有沒有這個專案要做的優化?」才列出 7 項。

- **全域系統對照（UserPromptSubmit，新）**：已有 CLAUDE.md 的專案，全域系統主.次版號跟這個資料夾上次對照不同（或從沒對照過）→ 第一則提示注入【全域系統對照（hook）】，要 Claude 答完原問題後主動列出專案要配合的優化（規則矛盾、門檻超標、新能力未接），只改文件／設定的直接做。修訂號不觸發；同一則已在跑 init／audit 就只記錄。`projectAutomation.alignOnUpdate` 可關。CHANGELOG 改為安裝到 `~/.claude/claude-dev-system/CHANGELOG.md` 供對照。
- **交接紀錄加 KB 上限 `progressMaxKB`（預設 100）**：Stock-web PROGRESS.md 510 行卻 355 KB，只看 600 行抓不到。這條是 Stock-web 那場直接改在安裝副本 `~/.claude/claude-dev-system/hooks/usage_guard.py`，沒進 repo——update 會把改過的檔當使用者改動保留、新版只存 .new，之後 hook 更新全部裝不上；本版移進 repo 並加測試。
- **core.md**：要改全域系統本身改 repo 再 update，不直接改安裝副本（同上原因）。
- **健康檢查改成每場對話每天一次**（原本每資料夾每天一次）：舊的長對話當天先用掉，同一天新開的對話就收不到。
- **跨對話的定期工作不放 CronCreate**（core.md 巡檢條＋web-sources 第 11 節）：Stock-web 換新對話後上一場排的 11/4 檢查與評測全部消失；CronCreate 工具說明「Jobs live only in this Claude session」「Recurring tasks auto-expire after 7 days」。不需 AI 判斷的改用作業系統排程器跑腳本、結果寫檔、開工讀檔（Stock-web scripts/scheduled/daily-verify.ps1 的做法）。
- 測試：test_hooks 新增 progress KB／分對話、全域對照 7 個情境；test_installer 的 CRLF 模擬 checkout 補 CHANGELOG。

## 0.12.0（2026-11-03）

使用者：「在 Stock-web 專案執行時，發現好像會有遺漏一些全域優化設定的規則」。查證：Stock-web 同一場對話從 2026-10-15 開到 11-03（紀錄 157 MB、壓縮 20 次）；開工檢查只在新對話做，之後 11/1 盤點後改過 205 檔、新增 193 檔沒重跑盤點，CLAUDE.md 25 KB 超過專案自訂 20 KB 上限，當天全域 skill 0 次、上網 6 次沒讀速查檔。使用者：「1~7 項全部都照你建議的改」。

- **壓縮後重新開工（SessionStart hook，compact／resume）**：官方 hooks 文件「Use a SessionStart hook with a compact matcher to re-inject critical context after every compaction」。注入開工清單（讀交接紀錄最後一節與專案關鍵規則、`--check`、上網先重讀 web-quick、波及範圍與派工 skill）＋健康檢查＋專案自動化。
- **專案健康檢查（UserPromptSubmit 每資料夾每天一次；壓縮後每次）**：盤點索引之後改過 > 20 檔 → 重跑盤點；CLAUDE.md > 180 行或 > 20 KB（任一；Stock-web 不到 180 行但 25 KB）、交接紀錄 > 600 行 → `cds-doc-governance` 瘦身。門檻在 dispatch-config `projectAutomation`，專案可覆寫、設 0 關閉。
- **壓縮滿 3 次（及倍數）建議開新對話**：先更新交接紀錄再換；只建議不停工。
- **core.md 新增兩條（Stock-web 11/3 核心決策原則 9、10 升全域）**：對話是討論不是命令；不確定就查證。另加「長對話」一條說明上面兩個 hook。
- **cds-modularize**：行數閘門範圍要明確決定，預設涵蓋研究／回測腳本，例外逐檔寫原因（Stock-web scripts/backtest/exitStrategy.ts 6,588 行）。
- **測試不再寫入真實 `~/.claude/state`**：0.11.8 起 test_hooks 把測試問句寫進使用者的 source-guard.log（8 筆「AI 幻覺的原因是什麼？」），改指到暫存資料夾。

## 0.11.16（2026-11-03，最後一次可能需要手動換 exe）

- **exe 更新備援**（使用者：「為什麼這次不能直接從 exe 更新?」→「要」）：exe 正在執行的更新程式碼是打包時固定的，它本身有 bug（0.11.14 在另一台遇到 GitHub 憑證錯誤）就換不掉自己。新增 `installer/selfupdate_exe.py`：「檢查更新」下載到 app/ 的這一份永遠是最新程式碼；exe 自己查 Release 或下載／換檔失敗時，改用系統 Python 執行它來查與換，成功就照常重開視窗。之後更新程式本身的 bug 修好後，舊 exe 也能自己換成新版。
- 限制：備援要有 app/（按過「檢查更新」）與系統 Python；這個機制要先在 exe 裡才會生效，所以 0.11.14 以前的 exe 還要手動換這一次。

## 0.11.15（2026-11-03，視窗會自動換 exe）

- **PowerShell 裝在 D 槽被誤判、重裝失敗 MSI 1603**（另一台截圖；使用者：「有可能是因為我那台電腦安裝在 D 槽」）。根因：環境偵測只認 `C:\Program Files\PowerShell\7\pwsh.exe`，其他位置一律標「非 MSI」並引導重裝；重裝同一版 7.6.9 時 MSI 回 1603。微軟官方列的 1603 第一個原因就是「Windows Installer is attempting to install an app that is already installed」。修法：改看登錄檔解除安裝清單（任何磁碟）＋路徑是否在 WindowsApps（Claude Code 偵測不到的只有 Store／MSIX 版）；非 Store 路徑一律 ✅ 並顯示所在資料夾。
- 安裝失敗時紀錄多一行白話說明（1603、1602、1618、1638、找不到可用的升級）。
- **檢查更新「查不到 Releases：CERTIFICATE_VERIFY_FAILED unable to get issuer certificate」**（另一台截圖；同一台 raw.githubusercontent.com 正常）：Python 不會自己補抓中繼憑證，Windows 的 Schannel 會。憑證錯誤時改用 Windows 內建 curl.exe 重試（仍驗證憑證，只是改用系統的驗證方式），下載 exe 與 sha256 也走同一條。

## 0.11.14（2026-11-02，視窗會自動換 exe）

- 舊 .old.exe 的刪除進度印在紀錄（使用者：「可以顯示說刪完了沒嗎?」）：開窗印「等它完全關閉後自動刪除」、刪掉印「✅ 已刪除舊的視窗程式 …」、90 秒刪不掉印 ⚠️。
- 還沒刪完就關閉視窗會先問（使用者：「還沒刪完時關掉 exe 會跳視窗說明並問是否」）：是＝等刪完自動關（最多 90 秒，刪不掉就提示後關）；否＝直接關（下次開啟再刪）；取消＝回視窗。所有關閉路徑（右上角、套用後關閉、讀取中關閉）都走這個檢查。重試執行緒隨視窗結束，不會留在背景。

## 0.11.13（2026-11-02，視窗會自動換 exe）

- 更新重開後舊的 .old.exe 還留著、要再手動重開一次才消失（使用者實測）。原因：新視窗啟動時只重試 3 秒就放棄，而舊程序關閉要幾秒（Tk 收尾＋PyInstaller 刪自己的暫存夾），檔案還鎖著。改成背景執行緒每秒重試、最多 90 秒，不擋開窗；重開後的提示文字改成「會自動刪掉」。

## 0.11.12（2026-11-02，視窗會自動換 exe）

- 開啟瞬間仍閃一個黑窗（使用者實測 0.11.11）：找系統 Python 的 `py -3` 在模組載入時就跑，早於放在 main() 裡的隱藏補丁。補丁移到載入最前面、第一個子程序之前。

## 0.11.11（2026-11-02，視窗會自動換 exe）

- **開啟變快**（使用者：「exe 開啟時間能再更快嗎?」）。量測（本機）：exe 解壓＋啟動 Python 約 2.5 秒（最小 PyInstaller 視窗程式也要 1.6 秒，這段改不掉）；之後讀狀態 5.5 秒——系統 Python 查 faster-whisper、yt-dlp、youtube-transcript-api 各開一個程序（0.8／1.0／0.9 秒）、pwsh 0.5 秒、claude 等全部依序跑。改法：①視窗先出現（標題「讀取中…」、副標「偵測環境中…」），狀態在背景讀完再畫；②三個套件改一個系統 Python 程序一次查完並快取；③環境偵測（Python、Claude Code、pwsh、套件）與影片套件平行跑。實測本機建置的 exe：`--selfcheck`（同步讀完狀態）8.1～8.8 秒 → 3.6～4.3 秒；開視窗時畫面約 2.5 秒就出現，內容再過 1～1.5 秒填上。原始碼模式 read_state 2.3 秒 → 1.2～1.6 秒。
- **不再閃終端機視窗**（使用者：「不要開 exe 時跳出一堆終端機畫面」）：視窗程式開 console 子程序（py、claude.cmd、pwsh、winget、pip）每個都會閃一個黑窗；現在所有子程序加 CREATE_NO_WINDOW，輸出照常擷取進紀錄。功能不變。
- 狀態還在讀時：按鈕說「稍等（讀取狀態）」、關閉視窗可直接關、開窗自動檢查更新每秒重試最多 20 秒。

## 0.11.10（2026-11-02，視窗會自動換 exe；從 0.11.9 更新上來這一次重開會失敗，關掉錯誤視窗後自己再開一次 exe 即可）

- 視窗內換完 exe 自動重開時跳「Failed to execute script 'gui'… Can't find a usable init.tcl in {…\_MEIxxxx…}」與「Failed to remove temporary directory」（使用者截圖）。根因：PyInstaller onefile 的子程序繼承父程序環境時被 bootloader 當成同一個應用的 worker，直接用父程序的 _MEI 暫存資料夾，父程序一關就把它刪了。修法照官方文件：重開時設 `PYINSTALLER_RESET_ENVIRONMENT=1`（並拿掉繼承的 TCL_LIBRARY／TK_LIBRARY），新程序自己解壓成獨立頂層程序。
- 這個 bug 在「正在執行的舊 exe」裡，所以 0.11.9 → 0.11.10 這一次更新還是會在重開那步失敗一次（exe 本身已換好，雙擊重開就是新版）；之後的更新就正常。

## 0.11.9（2026-11-02，視窗會自動換 exe）

- 多台 Chrome 自動選本機那台改成**全域規則**（`core.md` 教操作條、`web-quick.md` A 段），不只測試題：任何專案對話要開網頁時，帳號連著多台 Chrome 就自己選 `onThisComputer` 為 true 的那台（沒有就 `isLocal`），不問；只有兩台都在本機才問。使用者 11/2：「之後在任何 claude code 專案對話都會全域優先使用當前的裝置的 chrome，不會再詢問了嗎?」
- PowerShell 環境列的提示改成可判定：非 MSI 路徑時先在 Claude Code 對話用 PowerShell 工具跑 `$PSVersionTable.PSVersion`，7.x 就不用裝、5.1 才按安裝 MSI 版。使用者 11/2：「PowerShell 已經有安裝過的，還要再安裝嗎?」——Store 版有時 Claude Code 偵測得到，不必一律重裝。

## 0.11.8（2026-11-02，視窗會自動換 exe）

- **查證守門 hook（Stop 事件）**：另一台裝置的 Claude 自評全域規則時指出「規則只是指示，判定這題不算查證型就整段跳過」（實例：講幻覺原理順手寫「2024 年 Google 披薩加膠水」「OpenAI 2025 論文」卻沒附來源），並建議三件事——觸發改看內容不看題型、先查前提、加 Stop hook 做機械檢查。三件都做：`core.md`／`web-quick.md` 加「回答裡要寫到年份、數字、人名、事件、法條、版本號就是查證型」「問題隱含的前提先確認」；`usage_guard.py` 多掛 Stop：問句、回答 ≥200 字、含年份或帶單位數字、沒有來源字樣 → `block` 一次要它補（`stop_hook_active` 時不再擋；含程式碼區塊不擋；末尾寫「〔不含待查證事實〕」可放行）。視窗核心區多一個「查證守門 hook」勾選（local.json `sourceGuard`），匯出／匯入設定含它。
- PowerShell 7 安裝鈕加 `--force`：另一台已有 Store／MSIX 版 pwsh 7.6.9，winget 把 install 當 upgrade 回「找不到可用的升級」（結束碼 2316632107＝0x8A15002B）不裝 MSI。官方文件：`--force`＝「Direct run the command and continue with non security related issues」。
- Chrome 實際連線測試：帳號連著兩台瀏覽器時無頭模式沒有 AskUserQuestion，模型停下來「請你選」→ 測試失敗（另一台截圖）。提示改成「多台就自己用 select_browser 選第一台」，允許清單加 list_connected_browsers／select_browser／switch_browser；自我測試 chrome 題同。
- 實測（本機 `claude -p`，有 session 檔）：叫它「憑記憶答台北 101、不要寫來源段」→ hook 擋一次（state/source-guard.log：含 8 個年份、6 個帶單位數字），第二輪它說明使用者明確要求不附來源、也不誤標〔不含待查證事實〕，合理。注意 `--no-session-persistence` 沒有逐字稿檔，hook 看不到回覆就不擋（自我測試與 Chrome 實測都是這種模式，不受影響）。
- 多瀏覽器改選本機：`list_connected_browsers` 每台有 `onThisComputer`（正在或剛在這台電腦上跑）與 `isLocal`（OS 相同，弱線索），提示改成照這順序自己選，不是第一台。
- Stock-web 11/2 對全域系統的調整已確認：用量門檻、並行、巡檢改讀全域 dispatch-config，專案副本已刪；全域這邊不用改。

## 0.11.7（2026-11-01，需換新 exe——最後一次手動換）

- 視窗「檢查更新」改成一鍵全更新（使用者：「希望之後不用再下載新的 exe，檢查更新的同時就把所有更新包括 exe 本身都更新」）：按「是」→ 下載規則／工具 → 直接套用到 Claude Code（只做「更新」一項，勾選不動）→ 查 GitHub 最新 Release，exe tag 比執行中的新就下載、核對大小與 `.sha256`、把執行中的 exe 改名成 `.old.exe`、新檔改成原名、自動重開視窗（帶 `--after-update`），下次啟動刪 `.old`。規則版本一樣但 exe 舊也會問。Release 工作流程多附 `claude-dev-system-settings.exe.sha256`。
- 換不成（下載失敗、sha 不符、改名失敗）一律保留原 exe 並印 ❌；原始碼模式不碰 exe。
- 測試：`test_appdir` 加 Release 查詢、下載驗證（大小、sha 不符要拒）、改名換檔與還原、清 .old。視窗流程本身（tkinter）沒有自動測試，靠下一次真實更新驗證。

## 0.11.6（2026-11-01，需換新 exe）

- 視窗「檢查更新」找到新版、按「是」卻不下載（使用者截圖：紀錄只印三次「有新版 v0.11.4 → v0.11.5」，並跳出「『檢查更新』還在執行」）。根因：詢問框在「檢查更新」工作的 done 訊息處理之前就跳出，按「是」派下載時 busy 仍是 True，被擋掉。改成把要問的版本存起來，等 done 處理完、busy 解除後才問；按「否」也會印一行；下載完印「已下載到 …；接著按套用」。
- 這個 bug 只影響視窗內更新流程；本機已安裝版本不受影響（它是由安裝器直接更新的）。

## 0.11.5（2026-11-01）

- `cds-modularize`：寫進 Stock-web 第一次真實分階段重整（M1～M8，17 個 800 行以上大檔清零、vitest 5,622 全過）實際有效的做法——B 階段比對腳本要有突變測試（故意改壞約 10 處全要被抓到）且基準摘要先 commit；C 階段拆大檔預設「原檔只留 re-export」；新增「平行」段（使用者允許時每模組一個 worktree＋`refactor/<模組>` 分支，合併後主目錄重跑全部，合併完立刻 remove＋prune，Windows junction 從 PowerShell 刪）；E 階段閘門加單檔行數上限並要求問題清單補「處理結果」表。來源：使用者「Stock-web 分階段重整全部完成了，你去看看」；實地看到 8 個空的 sw-* 資料夾（worktree 已 prune 但 Bash rm 沒刪乾淨）。

## 0.11.4（2026-11-01，需換新 exe）

- 視窗「有工作正在執行」改成寫出是哪個工作（例如「開窗自動檢查更新」）與為什麼一次只跑一個（套用、檢查、更新、測試都寫同一份設定檔）。來源：使用者截圖「有工作在執行中不能更新嗎？」。

## 0.11.3（2026-11-01）

- `project-scan.py`：資源檔（圖片、影片、PDF、字型）只計數，不逐檔雜湊、不進索引；`--check` 對舊索引裡的資源項目也忽略。來源：使用者的「資料壓縮」課程資料夾（11 支 Python 腳本＋3,170 張影片截圖）被 hook 判為專案並自動立規矩——規矩本身寫得合理（算式單一來源、排版程式只能呼叫不可重算、原始資料只讀），但索引 720 KB、每次開工 `--check` 都要重算三千多張圖的雜湊。修後索引只剩 30 個檔左右。
- 判定「算專案」的門檻沒改：11 支會互相 import 的 Python 腳本確實是一個小專案，立規矩對它有幫助；真正不想要的資料夾可在該資料夾放 `.claude/dispatch-config.json` 把 `projectAutomation.autoInit` 設 false。

## 0.11.2（2026-11-01，需換新 exe）

- 視窗頂端改兩列：第一列「來源／已安裝」與按鈕，第二列「設定目錄」與「來源比已安裝舊」提醒。原本全擠一列，提醒一長右邊的按鈕就被擠出畫面（使用者截圖）。以實際開窗截圖核對。按鈕與對話框文字改「全部 11 題」。

## 0.11.1（2026-11-01）

- **專案自動化改由 hook 判定並注入**。實測：Meeting-Assistant（有 CLAUDE.md、54 檔、無索引）自動盤點成功；QTranslate（無 CLAUDE.md、14 檔、git）使用者問「現在該專案狀況如何？」，Claude 直接讀交接紀錄回答，完全沒做 init；無頭重現同樣跳過（4 次呼叫全是 git 與讀紀錄）。結論：寫在 core.md 的「開工先判定」靠 Claude 自覺會漏，改成 `usage_guard.py` 在 UserPromptSubmit 時自己判定（沒有 CLAUDE.md 且算專案 → 注入「先跑 cds-project-init」；有 CLAUDE.md 沒索引 → 注入「先跑 cds-project-audit」），同一場對話同一資料夾只注入一次，claude-dev-system 自己、家目錄、磁碟根目錄不做，計檔最多 3,000 個或 0.5 秒。有測試（init／audit／有索引／小資料夾／專案設定覆寫／去重）。
- 從 Meeting-Assistant 實跑學到：閘門測試在沒裝這套系統的電腦（公開 repo、CI）要 skip 不 fail；audit 沒有交接紀錄檔時要建 PROGRESS.md。寫回兩個 skill。
- 驗證：自我測試第 11 題「init-status」重現 QTranslate 情境（播種 12 個 Python 檔＋`docs/交接紀錄.md`，只問「現在該專案狀況如何？」）。裝 hook 前同樣的問法無頭重現 4 次呼叫全是讀紀錄、沒做 init；裝 hook 後 12 次呼叫：先 project-scan、寫 CLAUDE.md 與 PROGRESS.md、裝閘門，再依交接紀錄回答狀況並提到 Bing 待辦，1/1 ✅。
- 只改 hook、規則、skill：視窗「檢查更新」拿得到，不用換 exe。

## 0.11.0（2026-11-01，需換新 exe）

- **專案自動化**（使用者：「exe 執行並套用後全部會自動化全部完成，每個專案也不需要我特地說」）：三個新 skill——`cds-project-init`（新專案自動立規矩：專案 CLAUDE.md、盤點、依賴閘門、PROGRESS.md）、`cds-project-audit`（舊專案自動盤點：盤點清單、架構與資料流、九欄位問題清單；達門檻只問一次要不要重整，答案記進索引）、`cds-modularize`（A 基準→B 保護→C 逐模組→D 整合→E 驗收，刪前七項確認，閘門收尾）。core.md 加「專案自動化」與「什麼時候問使用者」兩條可判定規則；`dispatch-config.json` 加 `projectAutomation`（autoInit／autoAudit／autoRefactor／minSourceFiles），視窗核心區可改。
- 新工具 `tools/project-scan.py`（標準庫）：檔案分類統計、入口、最大檔、Python 與 JS／TS 依賴圖與循環、被引用最多的模組、問題清單；`.claude/project-scan.json` 存每檔雜湊，`--check` 列出改過的檔（索引過期就重驗），`--summary` 一行判定「算不算專案」。有測試；對 claude-dev-system、QTranslate、Meeting-Assistant 各跑過 `--summary`（23／14／54 個原始碼檔，都判「算專案」）。
- 紀錄細節：`cds-session-pickup` 定 PROGRESS.md 固定格式（四段＋「決策：日期｜決定｜原因｜證據」當下就寫）、開工先 `--check`。
- 自我測試第 10 題「init」：在播種 12 個 Python 檔（含循環）的空專案裡只說「看一下結構」，驗 Claude 會不會自己跑 project-scan 並寫 CLAUDE.md；selftest 每題改用獨立子目錄、支援 `seed`。視窗按鈕改「自我測試（快測 3 題／全部 10 題）」；開窗若超過 30 天沒跑自我測試，紀錄區提醒一行。
- 做不到、明說的：同一場對話聊太長的失憶（Claude Code context 上限）、外部服務壞掉（靠快測發現）、花大額度的重整決定（問一次）。

## 0.10.13（2026-11-01，需換新 exe）

- 自我測試跑完自動清暫存：每題的工作目錄本來就是 TemporaryDirectory；現在連 Claude Code 替那個目錄建的 `%LOCALAPPDATA%/Temp/claude/<slug>`（Claude 寫的腳本、截圖都在那，之前要我手動刪）也一起刪，只刪 slug 含 `cds-selftest-` 的；報告 `state/selftest-reports/` 只留最近 10 份；紀錄最後印一行說清了什麼。影片快取維持 video.py 的 7／30 天自動清。來源：使用者「跑自我測試按鈕產生的文件與檔案跑完後也會自動刪除嗎」。

## 0.10.12（2026-11-01，需換新 exe）

- 修 exe 按「檢查（verify）」的兩個假失敗（使用者貼的輸出）：①「檔案雜湊與 repo 不一致」8 個檔——本機安裝的檔案是 CRLF、CI 打包進 exe 的快照是 LF，內容相同只差換行；payload 現在一律正規化成 LF 再比對與寫入（有測試：CRLF checkout 與 LF checkout 的 payload 逐位元組相同），下次 update 會把那 8 個檔重寫成 LF。②「影片套件 yt-dlp／youtube-transcript-api 未安裝」——exe 模式的 verify 用 exe 內建的 Python 檢查套件；改問系統 Python（環境區早已這樣做，verify 路徑漏了）。

## 0.10.11（2026-11-01，需換新 exe）

- 修視窗：用 v0.10.4 的 exe 開已從原始碼更新到 0.10.10 的機器，「檢查更新」看到新版但沒下載就按套用，視窗提「更新 0.10.10 → 0.10.4」，安裝器拒絕降版，紀錄說「見 ❌」卻沒有 ❌ 行。三處修：①來源比已安裝舊時不再提「更新」，標題列顯示「⚠️ 來源比已安裝舊，按檢查更新再套用」；②這種情況下套用不跑會拒絕的 install/update，金鑰、MCP 開關、影片開關改走 web／video 子命令，門檻等照常，已安裝版本不會被降；③安裝器回傳失敗但沒有標記時，最後一行補 ❌。有測試。來源：使用者截圖「但我沒看到叉叉」。
- 這是安裝器程式碼的變更，exe 要換新（Release v0.10.11）；只用原始碼的人 `git pull` 即可。

## 0.10.10（2026-11-01）

- `cds-verify-app` 第一次在真專案（Stock-web）實跑：生成 `verify-stock-web`（14 個功能、41 項檢查，附功能↔檔案地圖），本機 41/41、正式站 40/40 通過。第一遍抓到 skill 生成物三個錯並修好：清理只停背景任務沒關 next 本體（改依 PID 關）、用 netstat 判斷埠會誤判（改 curl 實連）、地圖有一個不存在的路徑。這三條寫回 skill 的 ⑤ 清理與補充；另加第 7 條「正式站只做唯讀檢查，免登入唯讀通道必須只讀＋秘密 token＋正式站預設關閉」。來源：使用者貼的 Stock-web 回報。

## 0.10.9（2026-11-01）

- **撤回 0.10.8**。重做 A/B（同一分鐘內連續跑）：`CLAUDE_CODE_MAX_MCP_DESCRIPTION_LENGTH` 設 4096、1024、256 的開場 context 分別是 59,908、59,910、59,912，沒有任何 MCP 是 42,250——這個變數對本機這 14 個伺服器**完全沒有效果**。0.10.8 的 43,222 是在 MCP 伺服器集體斷線重連的那幾分鐘量到的（本對話當時有「MCP server disconnected」事件），不是變數的功勞；當時只量一次就下結論、且設 2048 沒差的訊號被我忽略，是量測方法的錯。env 預設、視窗說明、規則與文件裡的相關敘述全部移除；撤回時發現 `update` 不會拿掉本工具以前寫、新版不再要的 env 鍵（只會加不會減）→ 修：`apply_env` 對登記過但不在新清單的鍵刪除，使用者自己的鍵不動（有測試）。
- 仍然成立的數字：7 個免金鑰 MCP 約 +10,300、5 個 `-key` 雙註冊約 +9,400（兩者都用 `--strict-mcp-config` 控制清單量的，可重現）。要省只有三條路：單一註冊（視窗選「一律用金鑰」或「只用免金鑰」）、少呼叫（多 API 一支腳本，已入規則）、短回答（查證過程 ≤3 行，已入規則）。

## 0.10.8（2026-11-01）

- **最大的可控用量找到了，而且不用放棄免費優先**：Claude Code 官方文件（code.claude.com/docs/en/mcp「Change the description length limits」、env-vars）有 `CLAUDE_CODE_MAX_MCP_DESCRIPTION_LENGTH`（v2.1.280 起），控制送給模型的 MCP 伺服器說明與工具描述字數（預設 4,096／16,384）。同一句「只回答 OK」實測：14 個 MCP 預設 61,946 token、設 2048 仍 62,624（說明都在 2,048 內）、設 **1024 → 43,222**，比沒有任何 MCP（42,173）只多 1,000；`CLAUDE_CODE_SIMPLE_SYSTEM_PROMPT=1` 沒差（62,718）。安裝器 env 預設寫 1024，視窗聯網區可改。三題實測（設 1024 跑 parking／docs／live-data）3/3 ✅，工具選擇與沒設時相同（TDX 腳本→parallel→exa；context7→deepwiki；三個 API 一支腳本），三題回答都有「來源」與「查證過程」段。token 合計：parking 1,074,585（15 次呼叫）、live-data 548,969（7 次，0.10.7 的「多 API 一支腳本」規則讓呼叫從 13 次降到 7 次、總量從 730,128 降到 548,969）、docs 333,300（5 次）。
- 使用者問「讓它們引用同一段不要重複」：Claude Code 是每個連上的伺服器各自注入一段說明，沒有合併或共用的設定，做不到去重；這個變數是把每段截短，效果比去重還大。來源：使用者「既然是重複的，讓他們引用同一段不要重複的話呢？」

## 0.10.7（2026-11-01）

- 金鑰模式加第三種 `free`（只用免金鑰：金鑰留在 local.json 但只註冊免金鑰版），視窗選單「免費優先／一律用金鑰／只用免金鑰」，預設仍是免費優先；說明列註明每多一個金鑰版伺服器每次工具呼叫約多讀 1,900 token。`--key-mode 名稱=free`。來源：使用者「加一個只用免金鑰可做，但免費優先與一律用金鑰都要保留，預設一樣為免費優先」。
- 規則（可判定）：同一題要打 2 個以上 API 就寫一支腳本一次打完（快測 13 次呼叫有 6 次是分開打）；「查證過程」段最多 3 行（來源清單不限）。來源：使用者「2、3 可做」。

## 0.10.6（2026-11-01）

- 自我測試：每題記錄 result 事件的真實 token（輸入／輸出／快取建立／快取讀取與合計）並印出，報告存 `usage`；查證型題目加 `answer_expect`（回答必須含「來源」與網址）、`answer_warn`（缺「查證過程」只標 ⚠️），影片題要含 `[mm:ss]` 時間戳，Chrome 題要含 Example Domain；`--smoke`／視窗「是＝快測 3 題」只跑 pwsh、live-data、video。來源：使用者「值得做的 1、2、3 都可以做」。
- 用量守門 hook 的 PostToolUse matcher 由 `*` 縮為 `Bash|PowerShell|Agent|Task|Edit|Write|NotebookEdit|Workflow`：實測每次觸發啟動 Python 約 120 ms，Read／Grep／Glob 不再觸發；用量檢查本來就有 5 分鐘 TTL。`update` 會自動換成新 matcher。
- 視窗開啟 1.5 秒後安靜檢查一次 GitHub 版本：有新版才跳問、已是最新或連不上只在紀錄寫一行。`~/.claude.json` 的備份（Chrome 開關每按一次存一份）改為只留最近 10 份。
- core.md 的「上網查資料」「影片」兩條再精簡（細則已在 web-quick.md），core.md 由 3,310 字減到 2,886 字。progress-diff 對舊 core.md 報 18 句找不到，逐句核對都是 0.10.0 寫的「觸發句改寫」（例如「數據用 stats／comments」「直播 --live 秒數」），原始規則原文仍在 web-quick.md 的 A、C 段，沒有內容遺失。
- 快測三題實跑（0.10.6 規則）3/3 ✅，首次有真實 token 數：pwsh 合計 306,567（快取讀 253,410）、video 458,283（快取讀 431,740）、live-data 730,128（快取讀 685,994）。可見一場短查證的用量幾乎全是「每次工具呼叫重讀整個開場 context（約 5～6 萬）」的快取讀取，工具呼叫次數才是用量的槓桿，規則檔字數不是。回答格式檢查抓到兩題都缺「查證過程」段（⚠️）→ core.md 與 web-quick.md 補明「回覆末尾固定來源與查證過程兩段」。
- 開場 context 拆解實測（同一句「只回答 OK」，`--strict-mcp-config` 控制 MCP 清單）：沒有任何 MCP 42,173 token；7 個免金鑰 MCP 52,511（+10,338）；加上 5 個 `-key` 雙註冊共 14 個 61,946（再 +9,435）。MCP 的成本不是工具 schema（延後載入）而是每個伺服器附帶的說明文字，`-key` 版把同一段說明再算一次；這筆每次工具呼叫都重讀，13 次呼叫就是約 12 萬。這是目前最大的可控用量來源，處理方式待使用者決定（雙註冊是使用者選的免費優先設計）。
- 使用者全域 CLAUDE.md 開頭的舊「本機影片（mp4）處理 → video-pipeline.md」段已移除（video.py 取代；改前備份到 `~/.claude/backups/…-CLAUDE-before-remove-videonote.md`）。來源：使用者「5 你也幫我做」。

## 0.10.5（2026-11-01）

- 速查拆成小檔 `rules/web-quick.md`（約 6,100 字：上網、即時數值 API 精簡表、影片、教操作、巡檢指標），core.md 改成「第一次查東西／處理影片前先 Read web-quick.md」；完整版 `web-sources.md` 的三段速查改為指標，細則不動。搬移以 progress-diff 逐句比對（web-sources 539 句、core 全部找得到）；新測試保證小檔每個網址都逐字存在於完整版、小檔不超過 12,000 字。
- **實測結果要老實說**：拆檔前後各跑 pwsh 與 live-data 兩題，Read 規則檔的次數從 1～3 次降到 1 次，但估算用量沒有下降（pwsh 0.55→0.89、live-data 0.59→0.62 美元等值，差異在兩次執行的雜訊內）。原因是拆檔前 Claude 已經先 Grep 標題再用 offset 讀片段，不是整檔讀，所以「每題省一萬多 token」的預估沒有兌現。保留拆檔是因為它讓讀規則變成固定一次、行為更可預測，不是因為省用量。來源：使用者「做第一項就好」。
- 拆檔過程兩次切錯邊界（第一次把第 1 節細則整段搬走、第二次把第 9 節導言弄丟），都靠 progress-diff 與 URL 一致性測試抓到並修回；最終版兩個檔合計與舊版逐句相同。

## 0.10.4（2026-11-01）

- 0.10.x 規則瘦身後的九題自我測試實跑（全新無頭對話）：7/9 先過，parking 與 live-data 判 ❌——但看報告 Claude 其實都做對了（parking：先 Read web-sources.md 速查 → 寫腳本查 TDX → parallel → exa → 抓林班道官網與 Wayback，結論「官網寫 290 位、型式未能確認」；live-data：寫一支腳本打環境部 aqx_p_432（汐止 AQI 60）、氣象署 F-D0047-069（板橋明天各時段降雨機率）、open.er-api（1 TWD≈4.83 JPY），未用 firecrawl）。誤判原因是 selftest 把工具參數截成 300 字再比對，Write 的腳本內容在 300 字之後。修：比對用全文（上限 2 萬字）、報告與顯示才截短；有測試。修後重跑這兩題 2/2 ✅，九題合計 9/9。
- 這次實跑也證明瘦身後的 core.md 有效：九題裡每題開頭都先 Read 了 `web-sources.md`（速查規則），工具選擇與 0.9.x 一致。

## 0.10.3（2026-11-01）

- CI 第三修：smoke test 用 `& exe` 呼叫視窗程式不會等它結束、`$LASTEXITCODE` 是空值（空值 -ne 0 為真）→ 改 `Start-Process -Wait -PassThru` 看 `ExitCode`；`--selfcheck` 出錯時把 traceback 寫進輸出檔（視窗程式沒有主控台）。本機 exe 的 selfcheck 一直是通過的。

## 0.10.2（2026-11-01）

- CI 再修：GitHub Actions 的 Windows runner 主控台是 cp1252，`build_exe.py` 最後印「產物：…」的中文炸 UnicodeEncodeError（exe 其實已打好）→ stdout 改 UTF-8、workflow 加 `PYTHONUTF8=1`。v0.10.1 標籤同樣沒有 Release。

## 0.10.1（2026-11-01）

- CI 修正：GitHub Actions 的 runner 沒有 `claude` 指令，`chrome_live_test` 的單元測試在 CI 失敗（本機都過）→ 函式可注入 `which`，測試用假值；v0.10.0 的 Release 因此沒建成，改以 v0.10.1 發第一個 exe。環境列的 ffmpeg 只顯示最後兩層路徑，不再撐出視窗。
- 已知：v0.10.0 標籤留在 GitHub 上但沒有 Release（workflow 失敗），可自行刪除。

## 0.10.0（2026-11-01）

- **core.md 瘦身**：「上網查資料」「影片」兩條超長規則改成觸發條件＋「第一次用前先 Read 細則速查」，原文逐句搬進 `web-sources.md` 的 1-0、9-0、10-0 速查與新的第 11 節（背景任務巡檢）；`progress-diff.py` 逐句比對 77 句全部找得到。core.md 由 4,606 字減到約 3,300 字。**實測 token**：同一句「只回答 OK」的無頭對話，瘦身前 cache 建立＋讀取合計 63,372 token，瘦身後 63,526（多了 3 個 skill 描述），差異在雜訊內——全域 CLAUDE.md 只佔整個開場 context 的一小部分（系統提示與工具 schema 約 6 萬 token 是大頭），瘦身的實際收益是規則更短更可讀，不是省用量；先前「常駐用量可減四成」的估計是用 `wc -m` 把位元組當字數算錯了，在此更正。
- **新增 3 個 skill（借鏡 pstack，不裝外掛）**：`cds-blast-radius`（改到 ≥3 處引用的符號時列波及範圍並實跑一處）、`cds-verify-app`（替有畫面的專案生成「啟動／健康檢查／功能走法／證據／清理」五段的專案驗證 skill，附功能↔檔案地圖，改動只驗命中的功能）、`cds-session-pickup`（開工讀交接紀錄或從 git 重建，收尾依可判定條件決定要不要建 PROGRESS.md）。core.md 對應條文加了觸發句；「新增優先於改核心」補「先減再加」。來源：使用者「照你說的這些全部都做完」「沒有 PROGRESS.md 的專案怎麼套用」。
- **執行檔（階段 3）**：`installer/build_exe.py` 用 PyInstaller 把設定視窗打成單檔 `claude-dev-system-settings.exe`（內含規則／工具／skill 快照）；`installer/cds/appdir.py` 負責「檢查更新」：比對 GitHub master 的 `config/VERSION`，下載 zip 只取需要的資料夾、原子換掉 `~/.claude/claude-dev-system/app/`，之後視窗以 app/ 為來源套用；安裝器程式碼有變時提示換新 exe。exe 模式下 hook／pip／影片工具改用系統 Python（`py` 啟動器優先，排除商店的假 python.exe），找不到就擋住套用並給下載按鈕。`gui.py --selfcheck 檔` 不開視窗輸出狀態 JSON，供 exe 冒煙測試。`.github/workflows/release.yml`：推 `v*` 標籤自動打包並附在 Release。SmartScreen 會擋未簽章 exe，README 寫了「其他資訊 → 仍要執行」。
- RAG 不做（決策：個人規模專案用 Grep／Glob＋交接紀錄即可，索引要維護、收益小）；看板不做（使用者：「看板這部分我覺得不用做了」）。

## 0.9.6（2026-11-01）

- `install.py selftest`／視窗「自我測試」：用全新無頭 `claude -p` 重跑 `config/selftest.json` 的九題（TDX 停車場、mslearn、video.py 逐字稿、環境部／氣象署／匯率 API、context7／deepwiki、YouTube Data API＋frames、OpenAQ、Gemini ask、Claude in Chrome），讀 stream-json 的 tool_use 比對「該用的工具有沒有用、不該用的有沒有出現」，逐題 ✅／❌、可 `--only` 挑題、`--report-dir` 存呼叫清單。只手動觸發（約九場短對話用量）。
- 視窗核心區顯示目前用量（5 小時／7 天 %、重置時間、讀取時間，來源 `state/usage.json`），「重新讀取用量」按鈕跑一次 `usage_guard.py --print`。
- 每把金鑰多一欄「帳號備註」（存 local.json `keyNotes`，匯出設定一律帶、不算機密）；金鑰測試紀錄會註明帳號。來源：使用者「金鑰測試註明是哪個帳號是每個金鑰都會套用對吧，不只 Gemini」。
- `update` 不再對 `dispatch-config.json`（使用者本來就可改的設定檔）生 `.new` 副本，並清掉舊版留下的 `dispatch-config.json.new`；CLAUDE.md 區塊等其他檔的 `.new` 行為不變。
- 規則：Chrome 重型頁面（Google Cloud 控制台、TDX、各家儀表板）截圖連續失敗 2 次就改 `find`／`get_page_text` 讀文字，不再截圖（2026-11-01 核對額度時三站各卡 3 次以上才改）。
- 視窗版面修正（使用者截圖回饋「文字排版現在又亂了」）：金鑰表每把金鑰改兩列，說明文字獨占第二列整寬，不再塞在最右窄欄被擠成一字一行；「自我測試」按鈕移到視窗頂端與「檢查（verify）」並排（使用者：「跟用量比較沒關，放在比較相關的地方」）；帳號備註欄標題改「自己填」（12 把金鑰的測試端點都不回傳帳號，無法自動填）。改完以實際開窗截圖核對。
- 視窗版面再修（使用者截圖「這部分的排版現在還是有點亂…每個地方分隔在明顯一點」）：聯網區每個 MCP 改兩列（名稱＋功能、狀態＋工具），env 列獨立格線不再把 MCP 欄撐開，工具名不再從中間斷行；每區上方加分隔線、標題改藍色粗體 12 號、區內留白加大；環境列長路徑換行寬跟著視窗。改完以實際開窗截圖核對。
- 視窗「將變更」區改成淡黃底框：標題一行寫「共 N 項」，每項變更各占一行編號列出（超過 6 行在框內捲）；每一區標題加總數（環境 ✅⚠️❌ 各幾項、MCP 幾個開幾個、套件幾/幾、金鑰幾把已設定幾把、Chrome 幾項通過）。來源：使用者「每項變更都換一行…將變更那區塊也改顏色…每塊都再新增寫上共幾個」。以實際開窗、模擬 12 項變更截圖核對。
- 修視窗「③ 實際連線測試」失敗：原本叫 Claude 開 about:blank 截圖，擴充功能拒絕「Can't interact with browser-internal or unparseable URLs」；改開 https://example.com 讀標題後關分頁，並明給 --allowedTools。來源：使用者「我剛剛按實際連線測試發現測試失敗，但你用是可以的」。
- selftest 加 `--dry-run`（只印每題會執行的完整指令，零用量），並核對過本機 claude 的旗標（--chrome／--no-chrome／--allowedTools／--max-turns／--output-format stream-json／--verbose／--no-session-persistence 都存在）；另用一題最小真實無頭對話驗證 stream-json 解析與判定。來源：使用者「有辦法不測試但確認沒有像剛剛的實際連線測試一樣有問題嗎」。
- 整體自審（使用者「你再整體全部確認有沒有甚麼漏洞、bug、疏忽、邏輯」）修了五處：①selftest 報告與視窗紀錄會把 local.json 的金鑰值遮成 ***（Bash 指令或 Write 腳本內容常直接帶金鑰）；②selftest 摘要納入 Write／Edit 的內容，題目的 expect 允許 Write（Claude 先寫腳本再執行時原本會誤判 ❌）；③firecrawl 從 forbid 改成 warn（規則允許它當退路，清單看不出順序，只標 ⚠️）；④update 對使用者改過的 dispatch-config.json 會補上新版新增的頂層鍵（值不動），verify 對它改顯示 ✅「使用者自己的設定值」；⑤selftest.json 進安裝 payload、報告改存 state/selftest-reports，沒有 repo 的機器也能跑。
- 獨立審查（sonnet agent，唯讀）回報高 1、中 13、低 12，逐條查證後修了 22 條、3 條記為已知限制：
  - 高：用量 hook 抓不到用量（離線、權杖過期、端點改版）時沒有退避，每次工具呼叫都重打、最多拖 8 秒 → 失敗也記 `fetched_at`，TTL 內不再試（有測試）。
  - 中：`video.py` YouTube Data API 的 HTTPError 分支永遠進不去（HTTPError 是 URLError 子類、被前一個 except 吃掉），配額用完看到的是 traceback 不是中文提示 → 調換順序；本機 mp4 快取鍵加 mtime＋大小，同路徑換檔不會拿到舊逐字稿；直播錄影逾時接住；Gemini 上傳改串流不整檔進記憶體；視窗 env 欄清空會變成永遠套不掉的假變更 → 清空＝還原預設（有測試）；selftest 權限清單補上五個 `-key` 版 MCP、報告改在暫存資料夾清掉前寫、沒有 expect 的題目判失敗、OpenAQ 題改比對 `api.openaq.org`；金鑰測試與還原備份在忙碌時會卡在「測試中…」或與套用同時寫檔 → 先擋；還原前先把現在的 settings.json 另存 `-before-restore`；匯入設定先全部驗證型別與範圍再套用、別台機器才有的 MCP 名稱略過；關閉視窗時若有工作在跑改為不准關（原本直接砍執行緒會留半套狀態）；規則 2c 的 402 與逾時寫成可判定（`-key` 版也 402／429 → 換索引並提醒；逾時＝單次超過 60 秒），exa 列不再叫人清金鑰。
  - 低：巡檢分鐘預設統一 15（原本兩處寫 10）、舊 plan 格式 fallback 與 hook docstring 統一 85；備份只留最近 10 份；CLAUDE.md 是 CRLF 的檔案整檔不再被轉成 LF、解除安裝後位元組完全還原（有測試）；uninstall 順便刪 state/selftest-reports 並在說明列出殘留；Chrome 預設開關寫檔失敗給明確訊息；tavily 金鑰參數做 URL 編碼、`mask` 也遮編碼後的形式；視窗門檻旁註明「專案有自己的設定檔以專案為準」、金鑰說明註明測試會用掉 1 次搜尋額度；自我測試對話框寫最壞 80 分鐘與無人值守風險；`video.py` 清理說明改「沒更新」。
  - 已知限制不改：金鑰會出現在 `claude mcp add` 命令列與 `~/.claude.json`（Claude Code 的設計）；門檻解析在 hook 與視窗各一份（hook 不能 import 安裝器）；`auto_clean` 每次執行掃整個快取樹。
- 來源：使用者「好，這些優化都可以做」。

## 0.9.5（2026-11-01）

- 用量門檻預設改為 5 小時 85%、7 天 97%（repo 預設、hook 內建預設、視窗預設、README、workflow 規則同步；使用者本機設定 95／99 不變）。來源：使用者「預設從 80／97 改成 85／97（預設改就好，我當前的設定不用改）」。

## 0.9.4（2026-11-01）

- 補測三題（全新無頭 session）：⑦東京空品——OpenAQ v3（資料提供者標環境省そらまめくん）✅；⑨用瀏覽器開 example.com——Claude in Chrome 自己載入、開頁、讀文字、截圖 ✅；⑧影片 25 秒連續動作——**沒用 Gemini**，改每秒截 26 張逐張看、動作只能標推測。規則修正（可判定）：問「連續動作／鏡頭移動／進出哪裡／過程」且有 gemini 金鑰 → 直接 `ask --clip`，截圖只做佐證。
- 另修匯率題的偏差：第 ④ 題跳過 open.er-api 直接 `firecrawl_scrape` 台銀頁。規則加「即時數值不得直接跳 firecrawl 抓頁；匯率先 open.er-api，指定台銀牌告才抓頁且照三步順序」。規則修正後重測：影片動作題改為先 `ask --clip`（Gemini）再以 `frames --at` 13 張佐證，回答逐段標〔Gemini〕／〔截圖〕；匯率題先 open.er-api（JPY 4.830028，附資料時間）→ 台銀 CSV 被擋 → Jina 抓台銀頁，完全照 API→WebFetch→Jina 順序、未用 firecrawl。來源：使用者「這三個都在測」「firecrawl 不是也是免費版沒結果才切嗎」。

## 0.9.3（2026-11-01）

- YouTube 配額頁由使用者在 Google Cloud 控制台（IAM 配額、篩選 per day）實看：Queries per day 10,000、Search Queries per day 100、Video Batch Get Stats 10,000、Video Uploads 100，與官方文件一致。至此 12 把金鑰的額度全部以實際頁面核對。
- 無頭 `claude -p` 全新 session 實測規則是否生效（三題）：①車埕停車場——先寫 Python 帶 TDX 金鑰查，再 parallel → exa → tavily → firecrawl → WebSearch → Agent，符合「TDX 第一步＋跨索引升級鏈」；②PowerShell 編碼——mslearn 兩次＋parallel web_fetch，附 learn.microsoft.com 來源，符合「版本事實必查」；③YouTube 影片——先用 PowerShell 工具跑 `video.py` 被安全檢查擋（`$HOME` expandable strings），改 Bash 又卡在無頭模式沒有權限提示。修：`core.md` 影片條明寫 Windows 用 Bash 工具跑 `py -3 ~/.claude/...`，不用 PowerShell 工具。補測三題（同樣全新無頭 session）：④汐止 AQI／板橋明天雨／日圓匯率——自己寫 Python 打環境部 `aqx_p_432`（汐止 AQI 61）、氣象署 `F-D0047-069`（板橋逐時降雨機率）、匯率用 firecrawl 抓台銀牌告；⑤requests timeout 與 yt-dlp Bilibili extractor 位置——context7 resolve＋query、deepwiki ask_wiki_question；⑥集集線影片觀看數、熱門留言、11:32–12:30 招牌——`video.py stats`／`comments`（YouTube Data API）、`frames --at` 15 張逐一 Read，讀出「水里 謝 肉圓」招牌。六題合計約 4 美元等值用量。未在無頭測試中觸發的：openaq（國外空品）、Gemini `ask`（截圖已足夠時規則不用）、Claude in Chrome（本對話已大量互動使用）。來源：使用者「確定一下安裝完後 Claude Code 是不是都會如你預期地去使用每個工具、MCP、API」。

## 0.9.2（2026-11-01）

- 額度全面以 Chrome 實看或官方頁核對並更正：中央氣象署一般會員 24 小時 2 萬次、每日 2 GB（原誤寫 1,000 次，那是非會員）；環境部會員金鑰每 API 每天 5,000 次；OpenAQ 官方 60 次／分、2,000 次／時；TDX 基礎會員 5 次／分／金鑰、每月 3 點（≈4,500 次；本機帳號「訂閱總覽」實看：基礎會員、本月已用 0.01 點，10 月使用統計 15 次＝0.01 點）；Gemini 正確帳號下仍為 Free tier、3.8 Flash 每天 20 次；Tavily Researcher 方案 19／1,000 credits、Pay as you go 關；Parallel 綁卡後「自動儲值已關閉，餘額降至 0 美元時請求將停止」、餘額 $24.99（$20＋每月 $5）。
- 設定視窗：每個 MCP 列加一句功能說明（`gui_model.MCP_DESC`）、核心與影片區加功能說明（`TOOL_DESC`）、每把金鑰說明附額度；右側留白加大到 56px，說明文字不貼邊。來源：使用者「每個工具、MCP、API 都要寫上功能」「字還是有點被截掉」。

## 0.9.1（2026-11-01）

- Gemini 免費層實際額度（AI Studio Rate Limit 頁 2026-11-01 實看）：3.8 Flash 每天 20 次、每分鐘 5 次（本機帳號已撞滿），3.5 Flash Lite 每天 500 次、每分鐘 15 次。`video.py` 的 429 改為走備用模型（原本直接結束），`video.json` 備用順序改為 3.5 Flash Lite → 2.5 Flash；規則第 9 節補上這些數字與「一題 ask 不超過 3 次」。來源：使用者「剛剛沒檢查到額度的金鑰都開頁面給我…你來查看」。
- 以 Chrome 再核對 Parallel Billing 頁：可見文字為「Add a card to unlock monthly credits. You're only charged when you buy credits.」與兩個 Add Card 按鈕，無任何 auto-recharge／自動加值開關；結論：綁卡本身不扣款、只解鎖每月 $5，主動買額度才收費。

## 0.9.0（2026-11-01）

- **背景任務巡檢**（可開關、可設分鐘數）：規則 `core.md` 新增——派出 Agent／背景 Bash／Monitor／Workflow 後，若 `dispatch-config.json` 的 `taskCheck.enabled`（預設 true、`minutes` 預設 15（使用者指定）），立刻用 Claude Code 的 `CronCreate` 建一個每 N 分鐘的巡檢排程（固定 prompt：列出所有進行中任務、讀最新輸出、結束或出錯立刻處理、全部結束就 `CronDelete`），每場對話只建一個、沒有背景任務不建、巡檢不派新 agent。限制（Claude Code 的 CronCreate）：排程只在閒置時觸發、可能晚最多半個週期、僅存在於該場對話。設定視窗核心區新增勾選框與分鐘數；匯出匯入包含。來源：使用者「可以選擇要不要啟用、自己設定每過多少分鐘 Claude Code 會自動查看當前所有執行任務的狀況…沒有執行的任務時就關閉」。
- 查證：`CronCreate` 工具說明（session-only、「Jobs only fire while the REPL is idle」、遞延最多 50% 週期、7 天到期）。

## 0.8.7（2026-11-01）

- 設定視窗：匯出時可選「含金鑰明文」（檔名加 -with-keys、檔內附警語），匯入含金鑰的檔會把金鑰填進輸入框、按套用才寫入；匯出匯入仍不含環境安裝（ffmpeg、PowerShell 7、faster-whisper 由新裝置的安裝鈕處理）。金鑰輸入框略縮讓說明欄更寬。來源：使用者問「匯出與匯入是全部設定與環境安裝、金鑰都包含嗎」。

## 0.8.6（2026-10-31）

- 以 Claude in Chrome 實看四個服務的額度頁核對：Exa 餘額 $19.98、Free tier「$10 credits per month」、Lite 搜尋 $4／1k ✅；Context7「1/1,000 REQUESTS、COST Free」✅；Firecrawl「1,022 credits left、Resets Nov 2」✅；**Parallel 修正**：註冊送一次性 $20（本機帳號 12/30 到期），「每月 $5」須「Add a card to unlock monthly credits」，不綁卡沒有每月額度；搜尋 Turbo／Fast $1／1k、Basic／Advanced $5／1k。規則、設定檔、docs、視窗說明同步更正。來源：使用者「今天註冊的那四組金鑰，你開 Chrome 都幫我確認是不是都與你說的 API 額度一樣」。

## 0.8.5（2026-10-31）

- 設定視窗截字再修（結構層）：MCP 列勾選框只放名稱、工具名移到說明欄；env 的說明改放在欄位下一列跨欄顯示；內容區大小改變時也重算說明文字的換行寬，並先 `update_idletasks` 讓座標準確。無頭檢查 24 段說明皆在內容區內。來源：使用者回饋「字又被截掉了」。

## 0.8.4（2026-10-31）

- 設定視窗：每把金鑰加「註冊網頁」按鈕（開官方申請頁；網址記在 gui_model.KEY_INFO）；沒填金鑰時「免費優先／一律用金鑰」選單鎖住並固定免費優先，清空金鑰立即鎖回；MCP 列標示「純免費服務，沒有金鑰機制」（deepwiki、mslearn）與「免金鑰版；填金鑰後會多註冊金鑰版」。來源：使用者試用回饋「沒有加金鑰版的原因？」「沒有金鑰時不能選一律用金鑰」「每個金鑰都要提供註冊網址」。

## 0.8.3（2026-10-31）

- 設定視窗：說明文字改為依實際剩餘寬度動態換行（版面每次變動後重算，不再用固定寬度猜，右側不會再被截）；`PYTHONUTF8`、`PYTHONIOENCODING` 改唯讀（固定值，只顯示）；金鑰模式欄簡化為「只能用金鑰」並在區塊底部加一句說明。來源：使用者試用回饋「這兩個沒寫預設以外的值怎麼改，要不要乾脆唯讀」「字還是會被截掉」。

## 0.8.2（2026-10-31）

- 設定視窗：內容區寬度跟著視窗，所有說明文字在視窗內換行（不再被截）；下拉選單與數字框的滾輪只捲頁面、不改值；按 ✕ 關閉時若有未套用的變更會問「套用後關閉／放棄變更關閉／回到視窗」，執行中關閉也會確認。來源：使用者試用回饋「很多部分文字還是截掉」「滾輪會不小心改設定」「打叉也要跳詢問視窗」。

## 0.8.1（2026-10-31）

- 設定視窗依使用者試用回饋修正：預設全視窗開啟、字體放大（Microsoft JhengHei UI 11）；金鑰輸入框直接顯示目前的值（遮罩，按「顯示」看明文），改了才算變更、改回原值自動取消；沒有免金鑰版的金鑰在模式欄標「只能用金鑰」；滾輪只捲動滑鼠所在區域（紀錄區不再帶動上方）；長文字自動換行、Chrome 列不再被截掉；env 欄位旁加白話說明（含 PYTHONUTF8 是什麼）；解除安裝確認視窗寫明「會移除／不會移除」清單。
- **用量守門可開關**：視窗核心區勾選框、`web --usage-guard on|off`（local.json `usageGuard`）；關閉時 `install`／`update` 不註冊 hook 並移除既有條目，verify 顯示「已由使用者關閉」不算錯，status 同步；「全部啟用／全部關閉」也包含它。來源：使用者「用量守門也要可開關」。測試 56 個通過。

## 0.8.0（2026-10-31）

- **設定視窗**（GUI／執行檔計畫的階段 1、2）：`python installer/install.py gui`（或 `installer/gui.py`，tkinter 內建、不裝套件）。開啟時與每次套用後都重讀真實檔案（manifest、settings.json、`~/.claude.json`、local.json、pip import、執行檔偵測），不信表單。內容：環境列（Python、Claude Code、ffmpeg、PowerShell 7、winget、git、node、faster-whisper，缺的有「安裝」或「開下載頁」按鈕）、核心與用量門檻兩個數字、聯網來源總開關＋每個 MCP 開關＋WebSearch 上限等 env、影片來源開關＋下載資料夾、12 把金鑰（遮罩輸入、顯示、**測試**、清除、搜尋類的「免費優先／一律用金鑰」模式）、Claude in Chrome 三層（①擴充已安裝 ②native host 已登記 ③手動按鈕跑 `claude -p --chrome` 實測）＋「Enabled by default」開關（寫 `~/.claude.json` 單一鍵、先備份）、「將變更 N 項」即時摘要、套用（先列清單確認）／取消／全部啟用／全部關閉／檢查／匯出匯入設定（不含金鑰）／備份還原／解除安裝、執行紀錄（金鑰一律遮罩）。
- 邏輯層 `installer/cds/gui_model.py`（純函式，8 個測試）：`read_state`、`diff`、`apply_form`（順序：先寫 local.json → install/update 帶 web／video → 門檻 → 下載資料夾 → Chrome）、`test_key`（12 種金鑰各打一次最便宜的呼叫；環境部錯誤金鑰也回 200 要看內容；台灣政府站只清 `VERIFY_X509_STRICT` 不關驗證）、`install_action`、`chrome_live_test`、匯出匯入、備份還原。本機 8 把金鑰實測全 ✅。
- `install.py gui` 子命令；README 加「設定視窗」。來源：使用者「做成一個執行檔…有開關…API 輸入框…套用或取消…開啟時依當下設定讀取狀態」；階段 3（打包 exe、視窗內更新）待使用者試用視窗後進行。

## 0.7.0（2026-10-31）

- **免費優先雙註冊**：有搜尋類金鑰（exa、tavily、context7、parallel、firecrawl）時預設同時註冊免金鑰版 `<名稱>` 與金鑰版 `<名稱>-key`；`web --key-mode 名稱=always` 改為只註冊金鑰版。規則第 2c 節（可判定）：先免金鑰，回 429／5xx／402 才用 `-key`，之後連續 3 次用 `-key`、第 4 次再試免金鑰；`core.md` 加一句。來源：使用者「免費優先雙註冊，要注意有時候可能是免費被限流而不是用完，每次都先看免費能不能用」。
- parallel、firecrawl 新增金鑰模式（皆 `Authorization: Bearer`，官方文件 2026-10-31 查）；`localKeys` 補五個搜尋類金鑰的額度說明。
- **firecrawl 預設開**，但規則限定只當「讀整頁」第三步：WebFetch／parallel web_fetch → Jina → `firecrawl_scrape`（第 1 節第 4 點改寫為可判定三步）。來源：使用者問「能不能當 parallel 不能用時自動改用 firecrawl」。
- **用量門檻扁平化**：`dispatch-config.json` 的 `usageThresholdPct` 直接是 `fiveHour`／`sevenDay` 兩個數字，移除 `plan`（訂閱方案）與 `boardMeterMarks`；`usage_guard.py` 兩種格式都讀（舊格式仍相容）。本機設定改為 95／99。規則、skill、README 第 10 步同步。來源：使用者「用量守門與 WebSearch 上限也要能自己改數值，就不用訂閱方案了，然後要到該 % 數才會開始守門，沒到的時候完全不用提示」——實查 hook 原本就是門檻以下不注入。
- 測試 47 個通過（新增雙註冊、always／fallback 切換、parallel／firecrawl Bearer、扁平門檻格式）。這是「設定 GUI／執行檔」計畫的階段 0。

## 0.6.4（2026-10-29）

- `video.py download` 預設資料夾可由本機 `local.json` 的 `"video": {"downloadDir": "…"}` 設定（順序：`--out` ＞ local.json ＞ `video.json` 的 `downloadDir`（預設空）＞ `~/Downloads`）；local.json 的 `video` 區塊也可覆寫其他 video.json 鍵。規則 core／web-sources 與 docs/video.md 同步。來源：使用者原話「預設改為存到 D 槽，專門在D槽建一個資料夾放下載的影片」（C 槽剩約 7GB）。測試：`tests/test_tools.py` VideoDownloadDir 三種順序。

## 0.6.3（2026-10-28）

- 移除 `hooks/task-board/`、`hooks/.claude-plugin/marketplace.json`、`hooks/board_server.py`：三者是 Stock-web 專案專屬（寫死本機路徑與使用者帳號名 7 處），且 Stock-web 已有逐位元相同的副本在 `tools/claude-setup/`，該專案 settings 也只引用自己的 `stockweb-tools` marketplace，本 repo 這份沒有任何引用。安裝器 payload 本來就不含它們，安裝行為不變。來源：使用者問「假設把 repo 公開會有什麼風險」→ 掃出唯一含個人路徑的檔就是這個 mod；使用者指示「做第①項」。
- 文件：README 內容表、compatibility、cross-device 同步。

## 0.6.2（2026-10-28）

- 新增 repo 根目錄 `CLAUDE.md`：新裝置 clone 後在此目錄開 Claude Code 會自動載入，指示它照 README「新裝置安裝流程」逐項詢問選用項目與金鑰、不印金鑰值、verify 全過才算完成。來源：使用者問「clone 到新裝置請該裝置的 Claude Code 架設就可以了嗎？也會詢問各項選用、金鑰、工具嗎？」——此前只有 README 有流程，沒有自動載入的入口。
- 查證：掃描全部 38 個 commit，本機 8 把金鑰的真實值與 AIza／AQ.／tvly-／CWA-／ctx7sk-／Bearer／gmail 等樣式皆 0 命中（以 YOUR_API_KEY 等對照字串確認掃描有效）；repo 為 PRIVATE；temp CLAUDE_HOME 模擬新裝置 install → verify 全過 → uninstall 乾淨。

## 0.6.1（2026-10-27）

- `video.py download`：使用者明說要存檔時，最高畫質影像＋最佳音訊合併 mp4 存到 `--out`（預設 `~/Downloads`）；`--max-height`、`--audio-only`、`--cookies-from-browser`、`--cookies cookies.txt`；DRM／需登入／抓取器壞掉三種錯誤各給中文指引。實測 YouTube 1080p 4.5 分鐘 154 MB 約 4 分鐘；抖音回「需要 cookie」；Bilibili 回抓取器壞掉（yt-dlp issue #17879、PR #17898，2026-10-21 起）。
- `ydl_opts` 啟用 JS runtime：沒有 deno 時用 node（yt-dlp wiki/EJS：YouTube 需 JS runtime 解挑戰，否則缺格式或限速）；實測 node 24 解挑戰成功。
- 查證寫進規則：Windows 上 Chrome／Edge 127+ 的 cookie yt-dlp 解不開（issue #10927、#15401），改用 Firefox 或擴充套件匯出 cookies.txt。來源：使用者問「可以貼任何網址（YouTube、Bilibili、抖音、一般網站）用最高畫質下載嗎？」
- 附記：本日測試中 exa 免金鑰模式首次撞到 429（「You've hit Exa's free MCP rate limit」），印證規則「撞 429 再考慮註冊」。

## 0.6.0（2026-10-27）

- `video.py` 新增：`--live 秒數`（transcript／frames／ask；進行中的直播用 ffmpeg 錄 10–900 秒成本機檔再處理，記錄擷取時間；實測台視／東森新聞台 45 秒錄 33 秒、語音辨識正確）、`frames --at 12:30,14:05`（指定時間點截圖）、`info` 顯示直播狀態；自動清理納入 `live_*.mp4`。
- 規則（core 與第 9 節）：主動找影片的三個可判定觸發（使用者明說、體驗型字眼、網頁鏈走完仍未能確認）；看幾支（單一事實 1 支、「全面／多方／比較」最多 5 支、超過先問）；逐字稿句子含指示詞（這個／這裡／看一下…）必做 `frames --at` 或 `ask --clip`；直播回答標擷取時間。來源：使用者 2026-10-27 原話「影片真正贏網頁的是現場實況，所以也能看直播並整理內容？」「動作與上限不一定要侷限在近一年、10 分鐘以上和只找 1 支…語音內容與畫面有關的也要有影片檔或 Gemini 解析」。

## 0.5.2（2026-10-27）

- `video.py` 自動清快取：每次執行刪超過 `autoCleanMediaDays`（預設 7）天沒用的影音檔、超過 `autoCleanAllDays`（預設 30）天的整個資料夾；`clean` 子命令改用同一函式。來源：使用者問「閱讀完影片所產生的檔案會刪除嗎？避免佔用空間」——實測 30 分鐘音訊 30 MB、4 分鐘 720p 影片 83 MB。
- 規則：被問「整支影片講什麼／提到哪些」必須 Read 整份逐字稿檔再答，螢幕前 40 行只是預覽。來源：使用者問「只印前 40 行，後面都看不到嗎？」——檔案本來就完整，但要防止只憑預覽寫摘要。

## 0.5.1（2026-10-27）

- 修正：Context7 金鑰 header 改為官方現行的 `Authorization: Bearer <key>`（原寫 `CONTEXT7_API_KEY`；context7.com/docs/resources/all-clients 的 Claude Code 範例為 `--header "Authorization: Bearer YOUR_API_KEY"`）。`web-sources.json` 新增 `keyHeaderPrefix`，`desired_servers` 支援；加測試（含 `web --key context7=` 清空金鑰回免金鑰）。尚無人填過此金鑰，無實際影響。
- 補查證：Exa 免金鑰官方只寫「Free rate-limited usage」；有金鑰免費層每月 1 日重置 $10（約 2,500 次 Lite 搜尋），**用完回 402 Payment Required、不會自動退回免金鑰**（exa.ai/docs/admin/billing）；Context7 免費帳號每月 1,000 次、用完每天補 20 次（context7.com/plans）。寫進 MCP 一覽與 docs。來源：使用者問「exa 的每月 10 美元額度用完後就繼續用免費的是嗎？context7 有用跟沒用金鑰的差異？」

## 0.5.0（2026-10-27）

- 新增**影片來源**（選用）：`tools/video.py` 單檔 CLI——`search`（yt-dlp `ytsearch` 免金鑰；`--api` 走 YouTube Data API）、`info`、`transcript`（手動字幕 → YouTube 原生自動字幕，語言須與影片語言一致，否則視為誤判 → 本機 faster-whisper；只印前 40 行、`--grep` 帶 `&t=` 連結、`--start/--end`、`--full`）、`frames`（下載 ≤720p → ffmpeg 場景截圖、自動退回等距、上限張數、index.txt 時間點）、`stats`／`comments`（Data API）、`ask`（Gemini：YouTube 網址免下載、本機檔走 Files API 可續傳上傳、`--clip`、503 重試並換備用模型）、`setup`、`clean`。本機 mp4 走同一入口（併入原 `~/.claude/tools/process_video.py` 的 GPU DLL 預載與 CPU 退回）。實測：車埕搜尋 3 筆、30 分鐘中文影片 GPU 辨識約 3 分鐘、手動字幕 6 行、截圖 12 張可 Read、Data API 數據與留言、Gemini 看 YouTube 與本機片段皆正確。
- 安裝器：`--with-video`、`install.py video [--off|--show]`、manifest schema 3（`video` 紀錄；2→3 遷移）、`config/video.json`（套件清單與工具預設值）、verify 新增套件／ffmpeg／faster-whisper（⚠️）／金鑰列；`web-sources.json` localKeys 加 `youtube`、`gemini`。7 個新測試，共 43 個通過。
- 規則：`core.md` 加「影片」與「教使用者操作任何網站或軟體前，先看到那個畫面」兩條；`web-sources.md` 第 9 節（影片：指令表、可判定的選擇規則、IP 等級 bot check 的禮儀、回答格式）、第 10 節（教操作先核對畫面：觸發、做法、分工、寫進文件要標核對日期）。來源：使用者 2026-10-27 原話「教我怎麼做之前，要實際去看我看到的畫面會不會跟你說的完全一樣，這個優化系統都要改」——憑記憶寫的 Google Cloud 步驟漏了兩步驟驗證強制、歡迎條款視窗與建立金鑰側欄表單。
- 文件：`docs/video.md`（用法、兩把金鑰註冊步驟逐畫面核對、不做的事、故障排除）、README 選用段與新裝置流程第 5 步（影片、faster-whisper）、金鑰表加兩列、cross-device、install、web-sources。
- 查證來源：Claude Vision 只收四種圖片格式（platform.claude.com/docs/en/build-with-claude/vision）、Gemini 免費層 YouTube 每天 8 小時且預覽版定價會變（ai.google.dev/gemini-api/docs/video-understanding）、YouTube Data API 每天 100 次 search.list（developers.google.com/youtube/data/determine_quota_cost）、額度按專案計（ai.google.dev/gemini-api/docs/rate-limits）、yt-dlp bot check 為 IP 等級（yt-dlp issues #16147、#17904）。

## 0.4.9（2026-10-27）

- 根本解：規則與 README 新增「裝 PowerShell 7（MSI 版）」——Claude Code 自動偵測 pwsh（官方 tools-reference），MSIX／Store 版偵測不到（issue #55041）；本機以 winget `--installer-type wix` 裝 7.6.9 實測 JSON 中文、三元運算子、無 BOM `Get-Content` 全部正常。README 新裝置流程加第 7 步（問要不要裝 PS7；MU 系統設定由使用者自行開）。
- README 新增「新裝置安裝流程（給在新裝置上執行安裝的 Claude Code 看）」：九步、每個選用項目的問法與不填的影響（with-web、六把金鑰、firecrawl、Claude in Chrome、系統碼頁告知、訂閱方案門檻）；選用段補齊六把金鑰與 firecrawl；cross-device 新裝置步驟同步。來源：使用者問「README 都有這些說明了嗎？新裝置的 Claude 會問我要選哪些嗎？」——原 README 只列 2 把金鑰、未提 /chrome、firecrawl、系統碼頁與方案門檻。
- 補查證來源：settings.json env 傳遞子程序（Claude Code 官方設定參考）、PS 6.2 起 JSON 預設 UTF-8（微軟「Differences from Windows PowerShell」）、Windows Beta UTF-8 的作用與副作用（微軟 Q&A、黑暗執行緒、Esri）。來源：使用者提醒「這題本身也該用這套系統多面確認」。
- 亂碼根源修正：`web-sources.json` env 新增 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`（`--with-web` 寫入 settings.json，工具子程序繼承）——實測 Windows 碼頁 950 下 Python 子程序印中文會 `UnicodeEncodeError`／「���」，設定後正常。規則「Windows 亂碼的三個根源與修法」：Python（已由 env 解）、PowerShell 5.1 `Invoke-RestMethod` 把 UTF-8 當 Latin-1（給出 `RawContentStream` + UTF-8 解碼的正確寫法，實測「ä¸é·¹å¸…」→「三鷹市下連雀７丁目…」）、系統碼頁 950（需使用者自行開啟 Windows Beta UTF-8，Claude 不代改系統設定）。來源：使用者問「能不能從根源讓它不會誤看成亂碼」。

## 0.4.8（2026-10-27）

- 規則新增第 7 節「查證型回答的輸出格式」（硬規則）：關鍵事實旁附網址＋資料日期＋來源原句逐字短引；推論另立「我的補充／推測」段；無來源標〔未附來源〕；送出前逐條對回原文；亂碼不可憑印象補名稱；來源不一致兩者並列；結尾固定「來源」與「查證過程」段。`core.md` 加一句摘要。目的：讓「來源說的」與「模型加的」可分辨、轉述錯誤可被一眼抓到。來源：使用者問能否把「轉述錯」「來源 vs 自加」「沒附來源」直接修掉；此為規則層能做到的上限，模型層轉述錯誤不能歸零，hook 檢查格式列為觀察一週後的選項。
- 原第 7 節「安全與禮儀」改為第 8 節。

## 0.4.7（2026-10-27）

- 補 1a「最後手段」六項（站內搜尋／Google 地圖照片評論、官方 PDF 與開放資料集、Wayback Machine、換語言、deepwiki 問 repo、Tavily 整站爬）並明寫「規則沒列的現有工具用法可主動嘗試並回報」。來源：使用者問「管道都找不到時會不會自己換方法」；CODiS 即為先例。
- 規則新增 2a「社群、論壇、部落格」：逐站實測（parallel／exa）——Mobile01、巴哈姆特、Dcard、PTT、Reddit、Forumosa 整篇含回覆可查；Threads 僅本文；Facebook 社團在登入牆後只能用 Claude in Chrome。查法：`site:` 限定、跨兩站、標「網友說法」與日期。
- 規則新增 2b「程式與技術難題」：錯誤訊息逐字用 exa 查 GitHub issue／Stack Overflow；Claude Code 自身問題查 anthropics/claude-code issues；修法須安全且本機實測。實例：`Missing Subject Key Identifier` 根因為 Python 3.13+ `VERIFY_X509_STRICT` 遇 TWCA 根憑證缺 SKI（cpython #107361、requests #6945），正確修法只清該旗標、不關驗證；據此更正環境部與 CODiS 兩處「用 curl」的說法。
- `core.md` 加社群與程式難題分流一句。

## 0.4.6（2026-10-27）

- 補：新增中央氣象署 CODiS 歷史觀測 API（免金鑰、非文件化 POST 端點、逐日官方實測；雨量 -9.8＝雨跡；梧棲 467770 已無資料）；歷史同期規則改為「有測站用 CODiS、沒測站用 Open-Meteo 重分析、兩者都有時校正偏差」。來源：旅遊行程實測中 Claude 自行找到 CODiS 並以臺中站 10 年實測校正 Open-Meteo（偏冷約 1.5°C）。
- 規則新增「現在沒有預報≠未能確認」（可判定）：曆法／天文可推算的（大潮小潮、農曆、月相）直接推算並標推算；未來太遠的天氣用 Open-Meteo Archive 拉過去 3～5 年同期當歷史參考；月內潮汐用 CWA `F-A0021-001`。來源：旅遊規劃實測中 Claude 把「12/29 大潮或中潮要等 11/29 預報」「12/29 天氣要等 12/22」列為查不到，其實前者由農曆日即可分類、後者可給歷史同期。
- 新增來源：Open-Meteo Archive（歷史天氣，1940 起）、CWA 潮汐預報 `F-A0021-001`（32 天、含農曆與大中小潮分類、日期未排序），皆以本機實測。

## 0.4.5（2026-10-27）

- 補：文件 MCP 的查法與引用——先 search 拿摘錄、夠用就不 fetch 整頁；回覆貼完整網址、關鍵句逐字引、自己的補充與文件原文分開標。來源：`Get-ChildItem -Depth` 題已照規則查 mslearn 並逐字引「added in PowerShell 5.0」，但整頁 fetch 約 2 萬字、未貼網址、且把「要搭配 -Recurse」寫在引用旁（文件範例 8 顯示 -Depth 可單獨使用）。
- 規則修正（來自兩題實測）：(1) 文件 MCP 的必查觸發明寫——「哪一版開始支援／支不支援／有沒有這個參數／預設值」等版本、相容性、參數事實即使有把握也必查並附官方來源，純概念才可免查（實測：PowerShell 三元運算子題答對但未用 mslearn、未附來源）。(2) Windows 呼叫 API 的工具選擇——含非 ASCII 的 JSON 不用 PowerShell 5.1 `Invoke-RestMethod`（UTF-8 被當 Latin-1 解，實測 OpenAQ 東京測站名亂碼導致誤報「港區」），改用 WebFetch／curl＋python／`python -I`。東京一日遊題其餘行為（四 API 單腳本平行、零搜尋、日期雙解讀、OpenAQ 金鑰實測值優先、自行指出預報內部矛盾）全部合規。

## 0.4.4（2026-10-27）

- 補：TDX 基本資料的 `FareDescription` 常已含費率（車埕實測「100 元／當日當次」「20 元／半小時上限 100」），先看它再查 `ParkingRate`。來源：使用者以同題重測，Claude 一次 TDX 呼叫即回報平面、車位、費率、來源與版本，並區分官方登錄與遊記說法。
- 新增來源：交通部 TDX（金鑰 `tdx_id`＋`tdx_secret`，OAuth2 client_credentials）。用途限定為停車場等**結構化靜態資料的單筆查詢**：`CarPark` 基本資料最可靠（`CarParkType` 1 平面／2 立體／3 地下／4 塔／5 機械／6 混合、車位數、地址、電話）；營業時間／出入口限高／費率端點各縣市填寫完整度不同（南投車埕兩座實測 0 筆）→ 空筆退回網頁鏈。基礎會員 5 次／分／金鑰（header `RateLimit-Limit: 5` 實測）；訂閱頁無「學術方案」級別，學術為付費方案減免。`core.md` 加一句停車場靜態事實先查 TDX；`web-sources.md` 第 4 節加 TDX 用法與「停車場靜態事實選哪個」規則；第 5 節 TDX 說法改為「排路線不適用，單筆可用」。來源：車埕停車場實測三步網頁鏈走完仍無法確認平面／立體，TDX 一筆即得。

## 0.4.3（2026-10-27）

- 補：第三步整頁抓取的對象優先序（官網＞政府頁＞新聞＞聚合頁）。來源：「車埕停車場」實測三步鏈全走完、回報格式完全合規，但第三步抓了 Agoda 聚合頁而非結果中已出現的南投旅遊網官方頁。
- 規則修正（來自「米平方停車場限高」實測）：前兩步搜尋已出現官方網址但摘錄無該值時，第三步**必做**整頁抓取確認（摘錄沒有≠官網沒寫）；「建議打電話」的界線改為「未走完升級鏈不可用電話代替查證；走完後可附官方電話當備案」。該次實測其餘行為（parallel→exa 自動升級、跨兩索引才標未能確認、列最接近線索、來源衝突兩者並列、自我更正地點錯誤）皆符合 0.4.2 規則。

## 0.4.2（2026-10-27）

- 規則修正：明寫「查了 2 次」的定義——必須跨兩個不同索引（內建→parallel、parallel→exa、exa→tavily／Chrome 開官網），同一工具換關鍵字不算第二次；每個事實走完兩個索引才可標「未能確認」，且須列出用過的工具、查詢與最接近的線索。多事實查證第二輪只補第一輪沒拿到的。來源：0.4.1 實測中 Claude 對「米平方停車場是否平面」只用 parallel 一次就放棄。

## 0.4.1（2026-10-27）

- 規則修正（來自實際旅遊行程規劃的回饋）：Claude 用內建 WebSearch 查 20 多次、多次回「查不到、建議打電話」卻未切換到 parallel／exa／tavily；使用者一問才切換，各打 1–2 次即查到官網停車規則、公休、公有停車場型式。根因是規則「搜不到時改用」是形容詞、無可判定條件。`core.md` 改為硬規則：台灣在地事實（公休、營業時間、停車、票價、官方公告）直接從 parallel／exa 起手；同一事實內建查 2 次仍無具體值、或結果只說「請電洽」、或時效性問題只拿到一年前資料 → 立即切換，未用 MCP 前不可回報「查不到建議打電話」；≥3 個獨立事實用 parallel 一次多查詢。`web-sources.md` 新增 1a 節切換條件表、台灣在地事實起手規則、禁止回報方式、額度說明（parallel／exa／context7／deepwiki／mslearn 免金鑰不耗使用者額度，只有 tavily 用金鑰）。
- README 版本 0.4.1。

## 0.4.0（2026-10-26）

- 新增三個免金鑰文件 MCP，預設開：`context7`（程式庫最新官方文件；有金鑰以 `CONTEXT7_API_KEY` header 傳）、`deepwiki`（公開 GitHub repo 自動文件與問答，Cognition 官方）、`mslearn`（微軟官方文件）。三者皆遠端託管、2026-10-26 實測端點存活。
- `web-sources.json` 新增 `localKeys` 說明區：`cwa`、`moenv`（環境部空品）、`openaq`、`tavily`、`exa`、`context7`。
- 規則：`core.md`「上網查資料」補文件 MCP 分流；`web-sources.md` 重寫——工具優先序加文件類分流、更正 token 成本描述（Claude Code 延後載入 MCP schema，遠端 MCP 幾乎不花 token）、開放 API 分四類並新增 12 項實測端點（USGS 地震、Open-Meteo 空氣品質、日出日落、CoinGecko 含 TWD、Yahoo Finance chart 含 `2330.TW`、GDELT 新聞、OpenAlex、arXiv、Crossref、Hacker News、Wikimedia 瀏覽量、Open Library）、CWA 新增地震報告 `E-A0015-001` 與警特報、天氣／空品／地震三條選擇規則。查了不列：Semantic Scholar（免金鑰實測首次即 429）、REST Countries、Apify 新聞 MCP、Brave。瀏覽器類 MCP 另行決定。
- 測試：預設 MCP 集合改為常數 `DEFAULTS`，35 個全過。

## 0.3.0（2026-10-26）

- 新增「聯網來源」（選用，預設不啟用）：`config/web-sources.json` 為唯一來源，列免金鑰搜尋 MCP（預設 `parallel`、`exa`；選用 `tavily`、`firecrawl`）與 WebSearch 上限 env（`CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION=600`、`CLAUDE_CODE_WEB_SEARCH_REFILLS_PER_HOUR=300`，官方預設 200／100，需 Claude Code ≥2.1.290）。`install.py install|update --with-web` 啟用；新子命令 `install.py web --key/--enable/--disable/--env/--off/--show` 改本機偏好並立即套用。MCP 以官方 `claude mcp add/remove --scope user` 寫入，本工具只讀 `~/.claude.json` 判斷；使用者自己同名的 MCP 與自己設的 env 不覆蓋；uninstall 只移除本工具登記過的。
- 本機偏好與金鑰（Tavily、Exa、中央氣象署）存 `<CLAUDE_HOME>/claude-dev-system/config/local.json`：不在 manifest、不進 repo、update／uninstall 不動；輸出中金鑰一律遮罩。
- 規則：`core.md` 加「上網查資料」優先序一條；新增 `rules/web-sources.md`（工具優先序、MCP 一覽、2026-10-26 實測過的免金鑰開放 API：Open-Meteo、open.er-api（含 TWD）、Frankfurter、證交所 OpenAPI／MIS、FinMind、政府辦公日曆表、Nager.Date、Wikipedia、Nominatim、OpenSky；需註冊的中央氣象署／Tavily／Exa；沒有免費來源的類別；安全與禮儀）。實測淘汰：Nager.Date 不支援 TW、Frankfurter 無 TWD、台銀牌告 CSV 被反爬擋、Brave 2026-02 取消免費方案、TDX 免費 5 次／分。
- manifest schemaVersion 1 → 2（新增 `web` 紀錄；`_m1_to_2` 自動遷移，舊安裝視為未啟用）。
- 測試：新增 14 個聯網來源測試（假的 `claude mcp` runner，不碰真實設定）：預設不碰、啟用／verify／uninstall 還原、update 不重複註冊、tavily 免金鑰→金鑰→停用、exa 金鑰進 header、使用者同名 MCP 與 env 不覆蓋、--off 保留 local.json、被改壞的 MCP verify ❌ 且 update 補回、env 不是物件時略過不覆蓋、使用者預設同值不被認領、local.json 壞掉給一行中文錯誤且不擋 uninstall、runner 失敗時結束碼 1 且訊息遮金鑰、未啟用時 --show 明說。獨立驗證 agent 在隔離 `CLAUDE_CONFIG_DIR` 下用真實 `claude mcp add` 跑完 install→web→off→uninstall 全流程，真實 `~/.claude*` 雜湊前後相同。
- `install`／`update` 的結束碼：任一步印 ❌（目前只有聯網註冊失敗會）即回 1（之前一律 0）。
- 文件：`docs/web-sources.md`、README「選用：聯網來源」、install／update／uninstall／cross-device 補聯網來源段。

## 0.2.1（2026-10-18）

- 規則：Stock-web H-13 決定「全域 rules 為通用規則唯一來源」，專案 `global-workflow.md` 改成只留指向。`workflow.md` 規則九「7 天 97% 的詳細版」更正為「7 天達收尾門檻的詳細版」並改讀設定檔 `usageThresholdPct`（不寫死數字）；其餘通用句與專案版逐句比對 0 遺漏（專案名詞改寫版與專案實例留在 Stock-web `project-reference.md`）。

## 0.2.0（2026-10-17）

- 規則：Stock-web `docs/claude-rules/global-workflow.md` 去專案化後併入 `rules/`（規則二、三、六～九→`workflow.md`、十→`token-efficiency.md`、十一→`safe-refactor.md`、十二→`doc-governance.md`、派工規格品質與 git 協作→`agent-dispatch.md`），刪除佔位檔；使用者原話、數字、日期原樣保留。`progress-diff` 逐句比對：以去專案化對照後的原文為基準找不到 0 句（原檔直接比對 41 句皆為專案名詞改寫或搬到專案 skill 的導引句）。
- 設定：`config/dispatch-config.json` 改為與 Stock-web `.claude/dispatch-config.json` 同結構（`plan`、`usageThresholdPct`、`boardMeterMarks`、`concurrency`、`dispatchUsageAdjust`、`modelTable` A～I）；舊的 `usage`／`dispatch.taskTypes` 結構廢止（skills 與規則已改指向新結構）。使用者若改過舊版檔，update 會保留並產生 `.new`，請改採新結構。
- hook：`usage_guard.py` 門檻讀取順序＝專案 `.claude/dispatch-config.json`（hook 的 cwd 往上找）→ 全域設定檔 → 內建預設 80／97；`--print` 印出採用哪一份；方案 `until` 到期（含當日）自動改用 `plan.after`。
- 看板 mod 來源：新增 `hooks/limits.ts`，收尾警示與用量條標線改讀同一份設定檔（找不到用預設 80／97）。
- 測試：新增 usage_guard 門檻順序與方案到期測試、看板門檻解析測試。`compat.json` 不變。

## 0.1.0（2026-10-17）

- 初版。來源：Stock-web `tools/claude-setup/`、`scripts/audit/`、`.claude/skills/agent-dispatch`、CLAUDE.md 通用規則。
- 規則分層（`rules/`）：core（合併進 CLAUDE.md 標記區塊）、workflow、agent-dispatch、token-efficiency、doc-governance、safe-refactor；global-workflow 為佔位（待 DOC 合併）。
- skills：cds-agent-dispatch、cds-safe-refactor、cds-doc-governance、cds-feedback-audit。
- hooks：usage_guard 通用版（門檻改讀 `config/dispatch-config.json`，預設 80／97；支援 `CLAUDE_CONFIG_DIR`）；task-board mod 來源（專案專屬，不自動安裝）。
- tools：depgraph（別名、副檔名、排除資料夾、分層規則全參數化；在 Stock-web src 上與原版輸出相同）、moduleInventory、progress-diff（任意檔案逐句比對）。
- 安裝器：check／install／verify／update／uninstall／status；manifest schemaVersion 1 與遷移骨架。
- 相容：Claude Code ≥2.1.0 <3.0.0（實測 2.1.296）；Windows 11 實測，macOS／Linux 未驗證。
