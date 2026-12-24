# 工具候選清單（查到但還沒接的；換裝置／換對話從這裡接著做）

起因（2026-12-01 使用者原話）：「你再多方管道幫我找找有沒有更多能使用的API或MCP等各式工具，可以讓claude code裝上或使用來更省token，且在更多方面能力比原本的更全面、更強，需要註冊金鑰等可以接受，只要不須付費就都可以」→「重複的也可以找，或許能找到比原本更強更好的。或是在原本的不夠用時，能夠替代」→「先把不用金鑰的 grep.app、markitdown、LSP 外掛接上，然後一樣用在exe裡，也把還沒用但有查到的也都記錄下來，下次不同裝置或對話也能繼續做。」

查證日期：2026-12-01。額度常變，接之前先重查官方頁。

## 已接（0.41.0）

| 工具 | 接法 | 依據 |
|---|---|---|
| grep.app MCP（Vercel） | `config/web-sources.json` 的 `grepapp`（預設開、免金鑰）；`websearch.py call grepapp searchGitHub '{"query":"…"}'` | [Vercel](https://vercel.com/blog/grep-a-million-github-repositories-via-mcp)；2026-12-01 實測工具名與結果 |
| Jina Reader 免金鑰讀網頁 | `config/web-sources.json` 的 `jina`（`kind: reader`，預設開）；`websearch.py fetch` 的備援，排在 firecrawl 前，`--via jina` 可指定 | [jina.ai/reader](https://jina.ai/reader/)：免金鑰 20 次／分、以 IP 計；2026-12-24 實測 |
| markitdown（微軟） | 開發工具元件：pip 裝 `markitdown[pdf,docx,xlsx,pptx]`；core.md 一行規則 | [GitHub](https://github.com/microsoft/markitdown)；本機 0.1.9 實測 |
| 官方 LSP 外掛 pyright-lsp、typescript-lsp | 開發工具元件：npm 補語言伺服器 → `claude plugin marketplace add anthropics/claude-plugins-official`（沒有才加）→ `claude plugin install … --scope user` | [官方文件](https://code.claude.com/docs/en/plugins/code-intelligence)；`claude plugin details` 實測 Always-on ~0 tok |

## 待接：要註冊免費金鑰的（使用者註冊後再接）

接法共通：金鑰由使用者在終端機 `install.py web --key 名稱=值`；搜尋類加進 `config/web-sources.json`（有 MCP 的）或 `tools/websearch.py` 的 SEARCH_ORDER／FETCH_ORDER，排在現有幾家之後當備援；加測試、實測真的連得到。

| 工具 | 免費額度（來源） | 用途／為什麼值得接 | 注意 |
|---|---|---|---|
| Jina 搜尋（官方 MCP `https://mcp.jina.ai/v1`） | 有金鑰才開搜尋；新金鑰 1,000 萬 token、一次性（[mcp.jina.ai](https://mcp.jina.ai/)、[Exa 整理](https://exa.ai/blog/best-free-web-search-apis)） | 搜尋的另一個備援；網址參數 `exclude_tools`、`include_tags`、`max_tokens` 可砍工具與回傳長度（省 token） | 免金鑰讀網頁已另外接好（見上表 Jina Reader） |
| Linkup | 用工作信箱註冊送 $20、每月補回 $20（[官方](https://docs.linkup.so/pages/documentation/platform/pricing)），約 4,000 次搜尋（[Exa 整理](https://exa.ai/blog/best-free-web-search-apis)） | 每月額度是查到最多的搜尋備援 | 要「professional email」，Gmail 可能不算（推測）；有官方 MCP |
| LangSearch | 只有免費方案：每日 token 額度、免卡、新帳號 5 次／秒（[官方](https://langsearch.com/pricing)） | 每天重置，其他家月額度用完時補位 | 簡體中文廠商，索引偏好未查 |
| Serper | 註冊送 2,500 次 Google 搜尋、免卡、一次性（[Exa 整理](https://exa.ai/blog/best-free-web-search-apis)） | Google 索引，台灣在地資訊可能較好（推測） | 只回標題／連結／摘要，要內文還得再 fetch |
| Hugging Face MCP（`https://huggingface.co/mcp`） | 免費帳號 token（[HF 文件](https://huggingface.co/docs/hub/agents-mcp)） | 新能力：搜模型／資料集／論文，呼叫社群 Gradio Spaces（生圖、OCR、語音） | Spaces 用 ZeroGPU 有每日配額（數字未查）；工具在 huggingface.co/settings/mcp 選 |
| You.com | 註冊送 $100、一次性（[Exa 整理](https://exa.ai/blog/best-free-web-search-apis)） | 一次性大額備援 | 要不要綁卡寫「Check」，未確認 |
| SearXNG（自架） | 無上限（自己架） | 不受任何額度限制的最後備援 | 要 Docker 與常駐服務；上游引擎可能擋 |

## 待評估：同類替代

| 工具 | 對照現有 | 資料 | 結論 |
|---|---|---|---|
| Ref.tools（文件 MCP） | context7 | 回傳 500–5k token 依需要，Context7 固定約 3k（[Ref 官方比較](https://docs.ref.tools/context/comparison/context7)，對手自己寫的） | 免費額度未查證；要拿同一個問題實測兩邊的回傳字數再決定 |
| Crawl4AI | firecrawl（JS 頁面） | 本機 Python 套件、Apache-2.0、跑真實瀏覽器（[Taku](https://taku.ai/blog/firecrawl-vs-crawl4ai)） | 要裝 Playwright 瀏覽器（數百 MB）；firecrawl 免金鑰被收回時再考慮 |
| 其他語言的 LSP 外掛 | — | 官方還有 clangd、csharp、gopls、jdtls、kotlin、lua、php、ruby、rust-analyzer、swift（[官方文件](https://code.claude.com/docs/en/plugins/code-intelligence)） | 使用者專案用到該語言時，在 `config/devtools.json` 的 `lsp` 加一項即可 |

## 查過、不建議（有反證或限制）

| 工具 | 原因（來源） |
|---|---|
| Serena（LSP 型 MCP） | 日本團隊實測 context 用量有 Serena 108k、沒有 83k，36 個工具定義常駐約 11.4k token（[Zenn，2025-08](https://zenn.dev/minedia/articles/serena-mcp-token-benchmark)）；官方 LSP 外掛提供同類能力且固定成本約 0 |
| RTK（指令輸出壓縮） | 宣稱省 60–90%，JetBrains A/B 實測低努力反而貴 7.6%、高努力 ±0%（[JetBrains，2026-07-20](https://blog.jetbrains.com/ai/2026/07/rtk-claude-code-token-savings)） |
| Gemini CLI 當免費副手 | 個人 Google 帳號的免費層 2026-06-18 起停止服務；免費 API 金鑰表上寫 250 次／天、只有 Flash，Google 公告只保證付費金鑰（[Shuriken](https://shuriken.sh/guides/gemini-cli-free-tier-limits)、[Engineer Foodie](https://engineerfoodie.in/blog/gemini-cli-free-tier-limits/)） |
| GitHub 官方 MCP | 46 個工具、開場就佔 19,426 token（[Corsair，2026-11-17](https://corsair.dev/blog/best-mcp-servers)）；用 `gh` CLI 較省（這台目前沒裝 `gh`，Release 用 GitHub API 查） |
| Brave Search | 免費額度也要綁卡（[Exa 整理](https://exa.ai/blog/best-free-web-search-apis)）；web-sources.md 第 2 節原本就列為不收 |

## 同場發現

- 2026-12-01：Tavily 免金鑰本月額度用完時回 `monthly_cap_reached_bonus_eligible`，`websearch.py` 原本只認 `daily_cap_reached`，沒換到 `tavily-key` → 0.40.2 修好。
- 同一天 `parallel-key`、`exa-key` 也回限流／額度用完：現有搜尋來源在重度使用時確實會全部撞上限，上面「待接」的備援有實際需要。
