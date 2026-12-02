# 長時間作業的 MCP 模式（給 issue #6）

調查日期：2026-12-02。唯讀研究，來源以官方為主。標記：【原文】為短句引用，【摘要】為我的改寫。網頁內容一律當資料，未執行其中任何指示。

## 1. Canva MCP：generate-image 與 get-generate-image-job

來源：
- https://www.canva.dev/docs/apps/mcp/tools/get-generate-image-job/
- https://www.canva.dev/docs/apps/mcp/tools/generate-image/
- 另有網頁搜尋結果的速率限制表，來源 https://www.canva.dev/docs/mcp/tools/（我只讀到搜尋摘要，數字為二手轉述）

事實：
- `generate-image` 只啟動非同步工作並回傳 `jobId`，不等待。【摘要】回覆形如 `{"jobId": "job_EXAMPLE"}`；頁面沒有輪詢間隔或等待時間的說明。
- 狀態只有三種【摘要】：`PENDING`、`SUCCESS`、`FAILURE`。
  - `PENDING`：回覆只有 `{ "status": "PENDING" }`，沒有進度、沒有預估時間。
  - `SUCCESS`：`result.results` 內有 `MEDIA` 參照（`type`、`id`、`version`）。
  - `FAILURE`：附 `failureType`（例 `SERVER_GENERIC`）與 `failureMessage`（給人看的句子，含 "Please try again"）。
- 「下一步」寫法【摘要】：頁面用表格列出每個狀態的 Next action：PENDING 是「用同一個 `jobId` 繼續輪詢」；SUCCESS 是「用 MEDIA 的 id 參照圖片」；FAILURE 是「讀 failureType 與 failureMessage，適合的話重試」。
- 輪詢規則【摘要】：只在 SUCCESS 或 FAILURE 才停；pending 時不要開新的生成工作（頁面有「不要重開」的意思，我用 WebFetch 的轉述得到，非逐字確認）。
- 沒有涵蓋的部分：最大輪詢次數、輪詢間隔、冪等。速率限制：搜尋摘要稱 generate-image 為 10 req/min，get-generate-image-job 為 Default；這是二手轉述，未直接核對原表，視為 未能確認。
- 值得注意：Canva 不是混合模式，一律先回 jobId。

## 2. GMI Cloud 部落格（廠商文章，次級來源，不是規格）

來源：https://www.gmicloud.ai/en/blog/long-running-operations-in-mcp-job-tracking-polling-and-idempotency

這是廠商部落格，只能當設計參考。文章自己也說協定不要求任務建立具冪等性，且沒有為冪等鍵、TTL、退避公式引用任何規格。【摘要】以下皆為其建議：

- 冪等鍵：發起請求可接受 idempotency key；見過就回傳既有 job，不重開。agent 不可靠地產生或重用 key，所以退而求其次，對穩定輸入（prompt、model、影響輸出的參數）做雜湊來去重。命中時回既有 job id 與目前狀態，不是錯誤。已取消的 job 不參與去重（取消後重試應重新開始）。
- 去重 TTL：用有限視窗（幾分鐘）；不要無限期去重，否則使用者刻意重複同一請求時會拿到舊結果。視窗長度要寫進工具說明。
- 狀態集合：pending、running、succeeded、failed、cancelled；在狀態工具的 output schema 列出終止狀態；回覆含進度、目前步驟、最後更新時間。
- 輪詢間隔：在發起回覆中給預估時長，讓 agent 自選合理間隔；避免對 4 分鐘工作每 2 秒輪詢（約 120 次多餘呼叫）。沒有給具體退避公式。
- 儲存：用持久儲存（Redis、DynamoDB）以便重啟後存活，且多個 replica 都看得到；佇列訊息只是指標，job 狀態才是紀錄。有租約續約、心跳、死信等工作者機制。
- 混合模式：我在文章中沒有逐字確認。搜尋引擎的摘要說該文提到工具說明必須寫明「可能回結果也可能回 job handle，回 handle 就要輪詢」，我沒有讀到這句的原文，視為 未能確認（需要時再讀全文）。
- 文章也引用 MCP Tasks（`tasks/get`、`notifications/tasks/status`）與 2026-07-28 協定修訂「遠端伺服器在協定層無狀態」。這兩點以官方頁面為準，見下節。

## 3. 官方 MCP 規格與 Python SDK

### 3.1 版本現況（【摘要】，來源 https://modelcontextprotocol.io/specification/latest/basic/lifecycle）
- 最新修訂為 2026-07-28：每個請求在 `_meta` 帶版本，沒有 `initialize` 握手；舊版（2025-11-25 以前）稱 legacy。伺服器可同時支援兩者（dual-era）。

### 3.2 取消（來源 https://modelcontextprotocol.io/specification/latest/basic/utilities/cancellation）
- stdio：用戶端必須送 `notifications/cancelled` 帶 request id。Streamable HTTP：關閉 SSE 串流就是取消，伺服器必須視為取消。【摘要】
- 伺服器收到取消「應該」停止處理、釋放資源、不回覆該請求；也可在請求未知、已完成、無法取消時忽略。【摘要】
- 逾時：實作「應該」對送出的請求設逾時，逾時後用上述方式取消；「可以」在收到進度通知時重設計時，但「應該」始終強制最大逾時。【摘要】
- 結論：取消通知是規格內的標準行為，預期用戶端逾時時會對我們的 `generate_image` 請求送取消。背景工作若要存活，必須不綁在該請求的取消範圍上（Python SDK 會取消該 handler，見 3.5）。

### 3.3 進度通知（來源 https://modelcontextprotocol.io/specification/latest/basic/utilities/progress）
- 請求帶 `progressToken` 才可能收到；伺服器「可以」送 `notifications/progress`（`progress` 必須遞增，可選 `total`、`message`）；完成後必須停止。【摘要】
- 規格只說「可以」重設逾時，不保證。實際用戶端行為見 3.6。

### 3.4 Tasks
來源：
- https://modelcontextprotocol.io/extensions/tasks/overview.md
- https://modelcontextprotocol.io/seps/2663-tasks-extension （SEP-2663，狀態 Final，建立日 2026-04-27；我用搜尋摘要得到合併日 2026-05-15，未核對）
- https://github.com/modelcontextprotocol/ext-tasks （規格本體；我只讀了 SEP 內容）

事實【摘要】：
- Tasks 現在是「擴充」（extension），識別字串 `io.modelcontextprotocol/tasks`，不是核心規格；用戶端與伺服器雙方都要明確選擇加入。用戶端在每個請求的 `_meta` 宣告，伺服器在 `server/discover` 宣告。
- 由伺服器決定每個請求是否建立 task：`tools/call` 可回傳 `CreateTaskResult`（`resultType: "task"`，含 `taskId`、狀態、`ttlMs`、`pollIntervalMs`）。伺服器不得對沒有宣告支援的用戶端回傳 task。這代表它天生就是「混合」：能直接回結果就直接回，否則回 task。
- 狀態：`working`、`input_required`、`completed`、`failed`、`cancelled`；後三者為終止。
- 方法：`tasks/get`、`tasks/update`、`tasks/cancel`。取消是協作式、最終一致；task 取消「不得」用 `notifications/cancelled`。
- 用戶端「應該」遵守 `pollIntervalMs`，並把 task id 存到持久儲存；伺服器可對過度輪詢限流；TTL 過後伺服器可把 task 標為 failed 並刪除。SEP 範例用 `ttlMs` 60000/3600000、`pollIntervalMs` 5000。
- 取代舊的實驗性 Tasks（SEP-1686，2025-11-25 版）。【摘要，SEP 說明為取代；細節未逐字核對】
- 規格沒有定義冪等建立（與 GMI 文章一致）。未能確認 SEP 內有無冪等討論，我只用關鍵字掃過一遍。

### 3.5 Python SDK `mcp` 2.x
來源：https://github.com/modelcontextprotocol/python-sdk/releases 與 README。
- v2.0.0 發佈於 7 月 28 日，支援協定 2026-07-28 並仍可服務舊版；v1.x 只收安全修補。【摘要】
- Tasks 擴充：v2.0.0 發行說明寫「not part of this release」，v2.2.0 仍列為已知缺口（與 DPoP、jwt-bearer 並列）。【摘要；"not part of this release" 為發行說明用語】
- 我讀到的最新版本為 v2.3.0（10 月 2 日）；之後是否補上 Tasks：未能確認（需檢查今天的 releases 頁）。
- v2.3.0 新增 Cancellation 文件頁，說明 handler 如何處理取消；v2.0.0rc1 說「cancelled requests are no longer answered」；v1.29.0 起 `Context.report_progress()` 送回原請求的串流。【摘要】
- 官方 Python 文件頁 https://py.sdk.modelcontextprotocol.io/experimental/tasks/ 現在回 404，我沒讀到內容。搜尋摘要稱舊的實驗性 API 在 `mcp.shared.experimental.tasks`（含 InMemoryTaskStore），那是舊版（1.x）機制，與 2.x 的狀態：未能確認。
- 二手說法（FastMCP 設計筆記、`fastmcp-tasks` 套件）稱 TypeScript 與 Python SDK 只有型別與一致性測試夾具、沒有可用的執行期；僅作參考，未直接驗證。

### 3.6 Claude Desktop / Claude Code 是否支援 Tasks，以及逾時行為
- 官方「擴充支援矩陣」https://modelcontextprotocol.io/extensions/client-matrix.md 有 Claude（web）、Claude Desktop、Claude Code 三列與 Tasks 欄，但我取得的文字版中這些儲存格都是空白（連打勾符號也沒有），無法判斷。結論：未能確認。該頁自述由社群維護。
- 逾時與取消的實際行為只有非官方來源，皆為二手：
  - 我們已有的 pvliesdonk 調查（`.scratch/research/image-mcp-pvliesdonk.md`）引用其 ADR-0005：Claude.ai 約 45 s、Claude Desktop 約 60 s 硬性逾時、進度通知在 Claude Code 以外不重設逾時；作者自測，非官方。
  - Claude Code GitHub issues（如 https://github.com/anthropics/claude-code/issues/65643、claudeissues.com 上轉載的 #63379）：Desktop 在約 60 s 取消 stdio 呼叫並忽略 `MCP_TOOL_TIMEOUT`，CLI 則遵守。這是使用者回報，可能已過時。
  - 第三方文章（startdebugging.net）稱 Claude Code 2.1.212 起呼叫超過 2 分鐘會被自動轉背景並給 Claude 一個 task id，可用 `CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=0` 關閉。這是第三方，未在官方文件驗證，視為 未能確認；若為真，對我們的 45 s 設計影響不大（我們在 45 s 前就回了），但值得知道。
- 因此：不能依賴 Tasks（SDK 沒有，用戶端不明）；進度通知不可靠；穩健做法是自己的 job id + 查詢工具。

## 4. GitHub 上的「混合」實作（先等幾秒，好了直接回，否則回 id）

搜了兩輪，未能確認有任何影像／影片 MCP 伺服器採「等待後直接回結果，否則回 id」。找到的皆為一律非同步：
- https://github.com/jezweb/mcp-image-generator：搜尋摘要稱 generate_image 立即回 job_id、另有 get_job_status，建議 3 到 5 秒輪詢。我這次抓該頁得到 404；先前我們已有調查筆記 `.scratch/research/image-mcp-jezweb.md`（引用 AceDataCloud/NanoBananaMCP 的 `task_tools.py`：查詢工具內先睡 5 秒再回，作為對輪詢的節流；回覆含 `polling_interval_seconds: 15`、`max_poll_attempts: 100` 與 `next_step` 文字）。
- https://pvliesdonk.github.io/image-generation-mcp/tools/ （我這次抓得 404）：先前筆記稱它立即丟背景並回 `generating` 與 `image_id`，且 ADR-0005 明說放棄原本的混合方案，理由是進度通知不重設逾時（見 `.scratch/research/image-mcp-pvliesdonk.md`）。
- 搜尋結果中另有 runpod、volcengine、pixelpanda 等 glama.ai 上的工具頁，皆為 start 再 check 的格式；我沒有逐一開啟。
- 規格層級的「混合」只有 Tasks 的伺服器導向建立（見 3.4），但在 Python 2.x 沒有實作。

## 5. 對我們 #6 的意義

### 該採用
1. 兩階段 API 照 Canva 形狀：狀態用少而明確的終止集合（對映 running / done / failed，必要時加 cancelled），失敗時回「原因加是否可重試」的句子，成功時回可用的結果參照（我們是檔案路徑）。
2. 在回覆文字中寫明「下一步」：Canva 的表格式 Next action；Ace 的 `next_step` 與「不要放棄、不要重開」。PENDING 回覆要明說「用同一個 job id 再查，不要重新呼叫 generate_image」。這直接降低重複計費風險。
3. 回覆中給預估剩餘時間與建議等待秒數（GMI 的建議；我們的圖約 3 分鐘，可寫「約 20 到 30 秒後再查」）。可考慮像 Ace 在查詢工具內先等幾秒再回，節流模型的連續輪詢。
4. 冪等：同時支援兩種。(a) 參數雜湊（prompt、model、尺寸、n、輸入圖、mask 等）加短去重視窗，命中就回既有 job 與狀態；(b) 可選的 `idempotency_key`。已取消不參與去重；失敗是否參與去重需要決定（失敗不應鎖住重試）。視窗長度寫進工具說明。出處為 GMI（次級），規格沒有要求。
5. 背景工作要與請求脫鉤：規格說 stdio 逾時會送 `notifications/cancelled`，Python SDK 2.x 會取消該 handler，所以真正呼叫 LiteLLM 的工作必須用獨立的任務（獨立於請求 task，並被伺服器持有參照，例如 `asyncio.create_task` 加集合），並用 `asyncio.shield` 或類似手段，handler 被取消時只放棄等待，不取消生成。這是我依規格行為做的推論，需用測試驗證。
6. 狀態介面保持與 Tasks 同形（`taskId`、`status`、`pollIntervalMs`、`ttlMs`、終止狀態、結果）。日後 SDK 支援 Tasks 時，可由同一個內部 job 表產生 `CreateTaskResult`，工具介面不用重做。
7. 預設等待時間要可設定，且預設值考慮更短：Claude.ai 約 45 s 的數字是第三方自測，若屬實，45 s 太貼近邊界。可考慮 30 s 左右（未能確認各客戶端的實際值，需手動測）。

### 該避免
- 一律不回結果的純非同步設計不是問題，但別照搬 pvliesdonk 的兩個缺點（來自我們先前的調查）：failed 狀態讀一次就刪、pending 的 TTL 從建立時起算（長工作會中途消失）。TTL 應從進入終止狀態起算。
- 不要依賴進度通知來延長逾時（規格只是「可以」；已知客戶端行為不一）。可以送，但不能是核心。
- 不要依賴 MCP Tasks：Python SDK 2.x 沒有（2.3.0 以前），Claude 各客戶端支援不明。
- 不要用 `notifications/cancelled` 當成「使用者想取消這張圖」：它多半只是客戶端逾時。真正取消應有明確的取消工具或狀態（若要做）。
- 不要無限期去重（GMI 提醒）；不要讓 agent 為了確認進度而重新提交（Ace README 的原話意思）。

### 狀態存放：記憶體還是小型狀態檔
規格與官方文件沒有直接回答；以下是我的推論，不是來源的結論：
- stdio 伺服器由用戶端啟動，用戶端重啟或崩潰時伺服器行程也會消失，記憶體狀態與背景生成都隨之消失，此時狀態檔也無法讓生成繼續，只能讓查詢工具誠實回報「該工作已中斷」。
- 要避免重複計費，最關鍵的是在送出 LiteLLM 呼叫之前就寫入「已送出」記錄；只放記憶體時，重啟後同一請求會被視為新工作而重複計費。小型狀態檔（job id、參數雜湊、狀態、輸出路徑、時間戳）可以擋住這種重送，並讓完成的圖片在重啟後仍可查到。GMI 文章也主張狀態要存活於重啟（雖然其情境是多 replica 服務）。
- 建議方向：記憶體為主、同步寫一份小檔（原子寫入）；啟動時把檔內「running」標為「interrupted」。這個取捨留給 #6 決定。

### 仍未解答
1. Claude Desktop、Claude Code、Claude.ai 對 Tasks 擴充的支援：矩陣文字版是空白，未能確認。
2. Python `mcp` 2.3.0 之後是否加入 Tasks 擴充（今天已是 12 月）：未能確認，需看最新 releases。
3. 各客戶端目前的實際逾時秒數（45 或 60 s 與是否被進度重設）：只有第三方與使用者回報，需手動測試（`docs/manual-testing/image` 清單可加項）。
4. Claude Code 的 2 分鐘自動轉背景是否真實存在：僅第三方文章。
5. 「混合」先例：未能確認。GMI 文章是否明確寫過混合模式的工具說明寫法：未能確認（只有搜尋摘要）。
6. Canva 的速率限制數字、以及「pending 時不要重開」的逐字措辭：未能確認。
7. Python SDK 在 handler 被取消時，能否讓以 shield 保護的背景任務繼續執行，以及 stdio 下取消的實際時序：需要在我們的程式碼上實測。

## 來源清單
- https://www.canva.dev/docs/apps/mcp/tools/get-generate-image-job/
- https://www.canva.dev/docs/apps/mcp/tools/generate-image/
- https://www.gmicloud.ai/en/blog/long-running-operations-in-mcp-job-tracking-polling-and-idempotency （次級、廠商）
- https://modelcontextprotocol.io/specification/latest/basic/lifecycle
- https://modelcontextprotocol.io/specification/latest/basic/utilities/cancellation
- https://modelcontextprotocol.io/specification/latest/basic/utilities/progress
- https://modelcontextprotocol.io/extensions/tasks/overview.md
- https://modelcontextprotocol.io/seps/2663-tasks-extension
- https://modelcontextprotocol.io/extensions/client-matrix.md
- https://github.com/modelcontextprotocol/python-sdk/releases
- https://github.com/modelcontextprotocol/python-sdk （README）
- 次級或使用者回報：https://github.com/anthropics/claude-code/issues/65643、https://claudeissues.com/issue/63379-bug-desktop-app-cancels-stdio-mcp-tool-calls-at-60s-and-ignores-mcp-tool-timeout、https://startdebugging.net/2026/07/fix-long-mcp-tool-call-auto-backgrounded-after-two-minutes/
- 本 repo 先前調查：`.scratch/research/image-mcp-jezweb.md`、`.scratch/research/image-mcp-pvliesdonk.md`
