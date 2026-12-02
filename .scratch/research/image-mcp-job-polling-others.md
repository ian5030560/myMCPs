# 其他圖像 MCP 的「長時間工作 / 輪詢」設計：ex-takashima 與 sats4ai

研究日期：2026-12-02。範圍：issue #6（generate_image 等約 45 秒，之後回傳 job id，另有查詢工具）的參考對象。
方法：只讀 GitHub raw 檔、GitHub API、npm registry JSON、sats4ai.com 官方文件頁（純文字）。沒有 clone、安裝或執行任何東西。檔案內容一律當資料看待。

標記：**（原文）** = 逐字引用；**（摘要）** = 我的轉述；「未能確認」= 來源沒寫，或我沒讀到。

---

## 0. 結論先講

| 項目 | ex-takashima/openAI-gpt-image-1-MCP-SERVER | cnghockey/sats4ai-mcp-server |
|---|---|---|
| 找得到嗎 | 找得到 | 找得到，但**倉庫只是薄薄一層 stdio 代理**，真正的工作邏輯在他們的雲端（閉源）|
| 對我們的價值 | 有完整、可讀的「工作狀態在 SQLite」實作；同時是「別這樣做」的範例（取消無效、無去重、無重啟復原）| 倉庫本身幾乎沒有可抄的程式；但其**官方文件**對「逾時後重送同一請求不重複扣費」寫得很具體，最貼近我們的需求 |
| 重點發現 | `start_generation_job` **立刻回傳**（不先等 45 秒）；取消只改資料庫狀態，**不會中止**背景請求，且完成時會把 `cancelled` 蓋成 `completed` | 圖像工具 `generate_image` 是「即時結果」不是非同步工作；`check_job_status` 只用於影片、3D 等。圖像逾時的解法是 **paymentId + resultKey + 相同參數重送，2 小時內不重複計費** |

---

## 1. ex-takashima/openAI-gpt-image-1-MCP-SERVER

### 1.1 基本資料

- 讀取版本：`main` 的 commit `03b052bfbf0082b35a1135bbbbb2fbe21eb6e780`（2026-04-22T09:39:38Z，「feat: Support edit and transform in batch CLI (v1.4.0)」）。**（摘要，來自 GitHub API）**
- 授權：MIT（GitHub API `license.spdx_id`；根目錄有 LICENSE）。語言：TypeScript。
- 星數 1、fork 1、open issues 0、未封存。建立 2025-10-08，最後 push 2026-04-22。**（摘要，API）**
- 發行：GitHub releases 最新是 v1.0.4（2025-10-16）；npm 套件 `openai-gpt-image-mcp-server` latest = 1.4.0（2026-04-22 發佈）。**（摘要，API / npm）**
- 維護狀態判斷（摘要）：距今（2026-12-02）約 7 個月沒有新 commit，單人專案，星數極少。算「有在動但已停」，不是活躍專案。
- 非同步工作系統自 v1.0.3 起就有（CHANGELOG.md 約 119-126 行：「Async Job System」）。

### 1.2 工具清單與參數（共 11 個，下列只談工作相關）

來源：`src/index.ts`（工具定義約 368-480 行）、`src/tools/async-jobs.ts`。

| 工具 | 參數 | 說明 |
|---|---|---|
| `start_generation_job` | `tool_name`（必填，enum `generate_image`/`edit_image`/`transform_image`）、`prompt`（必填）、`output_path`、`model`、`size`、`quality`、`output_format`、`sample_count`（1-10）、`input_fidelity`（index.ts 368-423）| 啟動背景工作 |
| `check_job_status` | `job_id`（必填）| 查狀態 |
| `get_job_result` | `job_id`（必填）| 取結果；只有完成才可用 |
| `cancel_job` | `job_id`（必填）| 取消 |
| `list_jobs` | `status`、`tool_name`、`limit`（1-100，預設 20）、`offset` | 列表 |

另外還有同步的 `generate_image`、`edit_image`、`transform_image`、歷史查詢等（本研究不深入）。

**注意**：`start_generation_job` 的 `inputSchema` 沒有宣告 `reference_image_base64`、`mask_image_base64`，但 `async-jobs.ts` 第 18 行 `[key: string]: any` 與第 60 行會處理它們（摘要：schema 與程式不一致）。

### 1.3 啟動工具怎麼回

- **立刻回傳，不先等待。**（摘要）`startGenerationJob`（async-jobs.ts 55-113）建立資料庫紀錄後呼叫 `jobManager.startJob`；`startJob`（utils/jobs.ts 125-146）把 `executeJob` 的 Promise 放進 `runningJobs` Map 就返回，不 `await` 它。
- 回覆是純文字（非 JSON），原文（async-jobs.ts 98-103）：
  - `✅ Job started successfully!` / `🆔 Job ID: ${job_id}` / `🛠️  Tool: ...` / `💬 Prompt: ...`（超過 60 字截斷）
  - 最後一句 **（原文）**：「Use check_job_status to monitor progress and get_job_result to retrieve results when completed.」
- 工具說明字串（index.ts 368-372）**（原文）**：「Start an async image generation job that runs in the background. Use this for long-running operations or when you want to queue multiple generations. Returns a job ID that can be used to check status and retrieve results.」
- 沒有「先等 N 秒，快的話直接回圖」這種混合模式：同步工具與非同步工具是兩條分開的路，由 agent 自己選。（摘要）

### 1.4 查詢工具：狀態與回覆格式

狀態列舉（types/jobs.ts 第 8 行）**（原文）**：`'pending' | 'running' | 'completed' | 'failed' | 'cancelled'`。

`check_job_status` 回覆是多行純文字（async-jobs.ts 157-173），欄位：Job ID、Status（大寫）、Progress（百分比）、Tool、Created、Updated；再依狀態附一句提示：

- running：**（原文）**「Job is currently running. Check back in a moment.」
- completed：**（原文）**「Job completed successfully! Use get_job_result to retrieve the output.」
- failed：`Job failed: ${error_message}`；cancelled：`Job was cancelled.`

`get_job_result`（async-jobs.ts 193-277）：
- pending/running 時**丟 McpError**（InvalidRequest）**（原文）**：「Job is still ${job.status}. Please wait for completion.」；failed、cancelled 也丟錯。也就是「結果工具」對未完成回的是錯誤，不是狀態。（摘要）
- completed 時回純文字：Job ID、Tool、時間、Prompt、`Output Files (N)` 與路徑清單、History ID。
- 時間欄位用的是 `created_at` 卻標成「Completed」（246-249 行；摘要：小錯誤）。
- `progress` 是假的進度：啟動時 10、進 executeJob 時 30、完成 100（utils/jobs.ts 136、162-173、202）。沒有真實進度。（摘要）
- 所有回覆都是 `content: [{type:'text', text}]`；沒有 `structuredContent`。錯誤統一包成 `Error: ${message}` 加 `isError: true`（index.ts 約 618-630）。

### 1.5 工作狀態存放與重啟後

- 存放：**SQLite 檔**（`better-sqlite3`），資料表 `jobs`（utils/database.ts 64-81）：`job_id`、`created_at`、`updated_at`、`status`、`tool_name`、`prompt`、`parameters`（JSON 字串，含全部參數）、`sample_count`、`output_paths`、`history_uuid`、`error_message`、`progress`；另有 status/created_at/tool_name 索引。
- 預設路徑 **（原文）**（database.ts 20 行註解）：`{OPENAI_IMAGE_OUTPUT_DIR}/data/openai-gpt-image.db`；可用 `HISTORY_DB_PATH` 覆寫（24 行）。
- 記憶體只放 `runningJobs: Map<string, Promise<void>>`（utils/jobs.ts 25、29、140-145），用來保存 Promise 參考，**沒有任何地方讀它來去重或取消**。（摘要）
- **重啟後**：資料庫內的紀錄還在，所以重啟後仍可查到已完成 / 失敗的工作與輸出路徑。但**在我讀過的檔案（index.ts、async-jobs.ts、utils/jobs.ts、utils/database.ts）裡沒有啟動時把 `pending`/`running` 標成失敗或重跑的程式**；`running` 這個字串只出現在 `startJob`。（摘要）推論：行程被殺時留下的 `running` 紀錄會永遠停在 running。這是推論，我沒有實際執行驗證；未讀 `batch-manager.ts` 與 `cli/batch.ts`，所以那邊有沒有復原邏輯為「未能確認」。
- 清理：有 `cleanupJobs(olderThanDays = 7)`（utils/jobs.ts 291-306），刪除超過天數的 completed/failed/cancelled；**有沒有被呼叫過**未能確認（我只讀了部分檔案）。

### 1.6 取消、去重、並行、逾時、重試

- **取消**（utils/jobs.ts 221-238）：只做 `updateJob(status:'cancelled')`，沒有 AbortController、沒有中止 OpenAI 請求（grep `abort|signal` 在 jobs.ts、async-jobs.ts、generate.ts 皆無結果）。更糟的是 `executeJob` 結束時（200-205 行）**無條件**寫 `status:'completed'`，會把已取消的工作蓋回完成，而且那次生成仍會被 OpenAI 計費。（摘要，依程式碼推得；未實測）
- **重複送出 / 重複計費保護**：**沒有。**每次 `start_generation_job` 都 `randomUUID()` 新建工作（utils/jobs.ts 36）。`generate.ts` 的 `params_hash` 只寫進歷史表做「完整性驗證」（generate.ts 268 行註解），不用來去重。（摘要）
- **並行上限**：非同步工具路徑**沒有**（`startJob` 直接啟動，無佇列）。README 的「Concurrency Control… 1-10 concurrent jobs」（README.md 約 349 行）是指另一個**批次 CLI**（`openai-gpt-image-batch`），不是 MCP 工具。（摘要）
- **逾時**：`new OpenAI({apiKey, organization})`（index.ts 50-53）沒有設 `timeout`/`maxRetries`，所以用 SDK 預設；SDK 預設值本研究未查，「未能確認」。
- **重試**：README 說「Automatic retry for failed jobs」（README.md 51 行），但這是批次 CLI；我在 index.ts、async-jobs.ts、utils/jobs.ts、generate.ts 內 grep `retry` 無結果。MCP 工作路徑沒有重試。（摘要）

### 1.7 圖片怎麼回

- 一律**存成檔案，回傳路徑**（`get_job_result` 列出 `Output Files`，經 `getDisplayPath`）。工作結果裡沒有圖像內容區塊、沒有 base64、沒有 URL。（摘要）
- 同步 `generate_image` 可選縮圖（`shouldIncludeThumbnail`）回 image content（generate.ts 約 300-320 行）；工作路徑 `get_job_result` 只回文字。輸出路徑是從歷史紀錄反查出來的（utils/jobs.ts 189-197：用正則從結果文字抓 `📝 History ID:` 再查歷史表）——**脆弱**，文字格式一變就會抓不到路徑。（摘要）
- `return_base64` 參數在 generate.ts 第 32 行被解構、index.ts 有宣告，但我在 generate.ts 沒看到它被使用（摘要，未逐行追蹤）。

### 1.8 教 agent 下一步的說法（簡短引用）

- 啟動後：「Use check_job_status to monitor progress and get_job_result to retrieve results when completed.」
- 執行中：「Job is currently running. Check back in a moment.」（沒有建議等待秒數。）
- 完成：「Use get_job_result to retrieve the output.」
- 工具說明（`get_job_result`，index.ts 441-444）：「Only works for completed jobs.」
- 沒有任何「不要重複呼叫 start」的警告。（摘要）

### 1.9 測試

- 倉庫樹中沒有 `tests/`、`*.test.ts`；`package.json` 的 scripts 也沒有看到 test 指令（我只看了前 30 行；其餘「未能確認」）。僅有根目錄 `test-cross-platform.js`（2409 位元組，我沒讀）。.github/workflows 只有 `claude.yml`、`claude-code-review.yml`，無測試工作流程。（摘要）
- 結論：**工作系統沒有自動化測試**。

---

## 2. cnghockey/sats4ai-mcp-server

### 2.1 基本資料

- 讀取版本：`master` 的 commit `bce4db3b14576c145e7f912a9b73b25360b990c7`（2026-11-13T19:59:17Z，「docs: link our other open source projects」）。
- 授權：MIT。語言：JavaScript（GitHub 判定）。星數 2、fork 0、open issues 3、未封存。建立 2026-03-05，最後 push 2026-11-13。
- 發行：GitHub release v1.0.0（2026-03-13）；npm `sats4ai-mcp` latest = 1.5.15（2026-11-13）。
- 維護狀態（摘要）：近期仍有提交（約 3 週前），文件頁的 changelog 到 2026-11 仍在更新，算**活躍**；但星數極少，服務由單一廠商營運。

### 2.2 這個倉庫裡到底有什麼

倉庫檔案：`index.js`（97 行）、`server.js`（23 行）、`server.json`、`package.json`、`README.md`、`SECURITY.md` 等，共約 20 個檔。**沒有測試、沒有伺服器實作。**

- `server.js`（1-23 行）：stdio 代理，逐行讀 stdin 的 JSON-RPC，`fetch('https://sats4ai.com/api/mcp', {method:'POST'...})`，把回應寫回 stdout；`notifications/*` 直接丟掉；沒有逾時、沒有重試、沒有狀態。（摘要）
- `index.js` 3-4 行 **（原文）**：「This is a remote MCP server. No local process needed.」；54-63 行 `HELPER_TOOLS` 列表含 `check_job_status`、`get_job_result`。
- 因此**工作狀態、扣費邏輯、查詢回覆格式都在閉源雲端**，以下「怎麼運作」只能依 README 與官方文件頁（sats4ai.com/mcp、sats4ai.com/docs、/api/error-codes）整理，**不是原始碼**。文件頁會變動，我取回的是 2026-12-02 的版本；下文行號指我把頁面去標籤後的純文字檔，無法重現，所以我改引章節名稱。

### 2.3 工具與參數（與本題相關部分）

- README.md 188-190 行：`check_job_status`「Poll async jobs (video, 3D, audiobook, EPUB translation)」、`get_job_result`「Get completed job results」。
- 官方文件頁的參數範例（摘要）：`check_job_status` 與 `get_job_result` 都是 `{ requestId, jobType }`，`jobType` 取值如 `video`、`video-image`、`image-3d`、`transcription`、`epub-audiobook`、`ai-call`。
- 另有 `await_result({ requestId, jobType })`：一次呼叫等到完成，並在請求帶 progress token 時串流 `notifications/progress`（文件頁的 Tool 清單與 changelog；摘要）。
- **圖像不是非同步工具。**文件頁把 `generate_image` 列在「Paid Tools (instant result)」；非同步清單（`generate_video`、`animate_image`、`generate_3d_model`、`clone_voice`、`transcribe_audio`、`ai_call`、`epub_to_audiobook`）才需要輪詢。**（摘要）**所以「check_job_status 用於圖像」不成立，它只借我們參考「查詢工具的形狀」與「付費後逾時怎麼辦」。
- 付費流程：`create_payment` → 付 Lightning 發票 → 帶 `paymentId` 呼叫工具（README 195-200 行）。這部分（比特幣付費）與我們無關，只取「一次付款只能跑一次」的概念。

### 2.4 啟動工具怎麼回

- 非同步工具「立刻回傳 `requestId`」。文件頁範例註解 **（原文）**：`// Returns: { requestId: 'xyz789', status: 'IN_PROGRESS' }`；說明文字 **（原文）**「Async tools return a requestId. Use check_job_status to poll, then get_job_result to retrieve the output.」
- L402 HTTP 版回 `202 Accepted`，本文有 `jobId`、`jobType`、`status: "processing"`、`poll_url`、`poll_interval_ms: 10000`（文件頁 Async Jobs 一節，摘要）；並提到 202 回應含 `estimated_completion_ms`（docs 的 Troubleshooting；摘要）。
- 沒有「先等一下，快的話直接回結果」的混合模式，但 `await_result` 就是「等到底」的選項。

### 2.5 查詢工具：狀態與回覆格式

- 狀態值（文件頁）**（原文）**：`"IN_PROGRESS" | "COMPLETED" | "FAILED"`（webhook 內文）；L402 的 202 初始值寫 `"processing"`（小寫）。大小寫不一致。（摘要）
- MCP `check_job_status` 的完整回覆欄位**未能確認**（文件頁只給輸入範例與 `status.status === 'IN_PROGRESS'` 的輪詢迴圈）。
- 失敗時錯誤帶 `error_code`、`suggestion`、`example`，可重試者帶 `retry_after_seconds`，退款資訊放 `error.data.refund`（README 228 行與 `/api/error-codes`；摘要）。
- 一個有趣的細節（摘要，changelog）：曾出現「`check_job_status` 仍回報 COMPLETED，但 `get_job_result` 因付款已退款而拒絕交付（`RESULT_NOT_AVAILABLE`）」，也就是**狀態工具與結果工具的判斷可能不一致**。我們若有兩個工具要避免這種分歧。

### 2.6 狀態存放與重啟後

- 存放在 sats4ai 雲端（資料庫類型**未能確認**）；用戶端代理 `server.js` 無狀態，所以本地重啟不影響工作。（摘要）
- 工作與結果的保存期：結果下載連結約 1 小時有效；「回傳託管檔案連結」的呼叫可在 2 小時內重送；結果文字類的**不保存**（文件頁 Retry Safety；摘要）。
- 「付了錢但用戶端掛了」：自動對帳器約 15 至 90 分鐘後自動排入退款（文件頁 Troubleshooting；摘要）。長工作「30 分鐘無進度才判失敗」（changelog 的 translate-epub 項；摘要）。

### 2.7 取消、去重、重複計費、並行、逾時、重試

- **取消**：文件與 README 都沒有取消工作的工具。（摘要，未能確認雲端是否有）
- **重複計費保護（最值得看）**。文件頁 changelog（日期約 2026-10-28，同頁還有一項 2026-11-01 之前的相關修正）**（原文）**：「Send the SAME request again within 2 hours: on L402 with the SAME token, on MCP with the SAME paymentId, the SAME arguments and your resultKey.」 以及 **（原文）**「You do not pay again and the service does not run twice.」摘要其餘規則：
  - `create_payment` 與 `create_cart` 的每個項目都會回傳 `resultKey`（保密，證明你付過款）；重送沒帶 `resultKey` 會被拒絕。
  - 第一次呼叫還在跑時，重送會等最多 20 秒，然後回 202 / `processing`，叫你 15 秒後再送。
  - **參數與第一次不同的請求，永遠不會拿到舊結果**。大於 8 MB 的請求不保存。
  - `check_payment_status` 會顯示 `inProgress`，此時不會是 `readyToUse`。
  - 另一處（Retry Safety）說「付費請求本身不是 retry-safe：重送已驗證的呼叫會得到 `403 Service already used`」，除了回傳檔案連結的那一類（圖像、音樂、語音、PDF、檔案轉換）。（摘要）
- **並行上限**：只看到 `POST /api/mcp` 每 IP 每分鐘 240 次（文件頁 changelog；摘要）。每個工作的並行上限未能確認。
- **逾時**：MCP 工具呼叫「預設 30 秒」是某用戶端（Jan）的說明，不是伺服器的設定（mcp 頁；摘要）。錯誤碼 `TIMEOUT` 回 `retry_after_seconds` 約 20。
- **重試 / 備援**：後端遇到逾時、5xx、限流會改用第二個模型（changelog；摘要）；內容拒絕則不重試、直接退款。Webhook 以 0s / 5s / 30s 重試（文件頁）。
- 輪詢禮儀：「Respect poll_interval_ms on async jobs. Polling faster wastes requests and may trigger rate limits.」（文件頁 Production Checklist；原文片語，簡短引用）。

### 2.8 圖片怎麼回

- README 200 行 **（原文）**：「Result is returned — base64 image, text, URL, etc.」。生成圖片的呼叫則是回**託管檔案連結**（約 1 小時有效；重送時給「new download link」）。實際 MCP 內容區塊型態（image block 或文字連結）**未能確認**。

### 2.9 教 agent 下一步的說法

- 「Async tools return a requestId. Use check_job_status to poll, then get_job_result to retrieve the output.」**（原文）**
- 逾時錯誤時的規則是用 `error_code` 決定「重試 / 改寫 / 升級」，而不是看錯誤文字（README 228 行與 Production Checklist；摘要）。
- 重送訊息：「send it again in 15 seconds」（changelog；原文片語）。

### 2.10 測試

- 倉庫沒有任何測試檔（樹中只有 `check-server-json.js`，是發佈前檢查 server.json 的腳本，`prepublishOnly` 觸發）。伺服器本體閉源，所以**無從得知**其測試。（摘要）

---

## 3. 與我們草案（issue #6）的比較

我們的草案：generate_image 等約 45 秒，之後回 job id；查詢工具回 running/done/failed；客戶端取消後背景仍繼續；同一張圖不可被計費兩次；狀態在記憶體或小型狀態檔尚未決定。

| 問題 | 該抄什麼 | 該避開什麼 | 他們沒回答的 |
|---|---|---|---|
| 啟動方式 | 兩者都是「立刻回 id」，查詢工具名稱簡單。sats4ai 另給 `await_result`（等到底）的作法，可當「等 45 秒再回」的參考 | ex-takashima 把同步與非同步拆成兩套工具、要 agent 自己選；我們的「先等 45 秒、慢了才回 id」兩者都沒有 | 「先等 N 秒再降級成工作」兩者都沒做；如何在同一次回覆內同時帶「結果」或「工作 id」，沒有範例 |
| 狀態列舉 | 小而封閉的列舉，且終態明確（completed/failed）| ex-takashima 有 `pending`/`cancelled`，對我們多餘；sats4ai 大小寫不一致（`IN_PROGRESS` vs `processing`）| 沒有一個把「已完成但結果已過期 / 檔案已被刪」當獨立狀態處理 |
| 查詢回覆格式 | 回覆內附「下一步該做什麼」的一句話（兩者都有）；錯誤帶機器可讀的 `error_code` 與 `retry_after_seconds`（sats4ai）| ex-takashima 只回表情符號文字、無結構化欄位；`get_job_result` 對未完成回「錯誤」，會讓 agent 以為失敗；sats4ai 的狀態工具與結果工具可能互相矛盾 | 兩者都沒給 `structuredContent`；沒有告訴 agent「建議多久後再查」的欄位（sats4ai 只有 HTTP 版的 `poll_interval_ms`）|
| 狀態存放 | ex-takashima：SQLite 單表，參數整包存（含可重跑所需資訊），預設放輸出目錄下 `data/`；重啟後仍能查到終態 | 他們把**真正在跑的 Promise 放記憶體、狀態放資料庫**，兩邊不一致：重啟後 `running` 永遠不會結束（推論）；用正則從結果文字反查輸出路徑（utils/jobs.ts 186-197）很脆弱 | 沒有「啟動時掃描 running 紀錄並標失敗」的做法；沒有狀態檔的原子寫入或並行寫入說明（SQLite 之外）|
| 客戶端取消後背景是否繼續 | 兩者的工作都不依附於請求，客戶端斷線後繼續跑，這與我們的需求一致 | ex-takashima 的 `cancel_job` 只改資料庫，**不中止請求**且完成時會覆蓋 `cancelled`；若我們提供取消，要用 `asyncio.Task.cancel()` 並讓終態不可被覆蓋 | 兩者都沒回答「用戶端取消 MCP 請求（notifications/cancelled）時背景工作該怎麼辦」 |
| 重複送出 / 避免重複計費 | **sats4ai 的做法最好**：以 `paymentId + resultKey + 相同參數` 識別；第一次還在跑時重送會等最多約 20 秒再回「處理中，15 秒後再送」；參數不同永不回舊結果；保存期 2 小時；大於 8 MB 不保存。對應到我們：用「參數正規化後的雜湊」當冪等鍵，重複提交回同一個 job id | ex-takashima 完全沒有去重：agent 在 45 秒逾時後「再試一次」就會重複生成並重複計費 | sats4ai 的 `resultKey` 是付費場景的機制；**我們沒有付款憑證**，用什麼當「證明你就是第一次的呼叫者」沒有答案（可能直接用參數雜湊就夠）。也沒有回答「相同參數但使用者其實想要另一張」要如何讓使用者明確要求重生成 |
| 並行上限 | 無可抄（sats4ai 僅 IP 級限流）| ex-takashima 的工作路徑無上限；`sample_count` 最多 10 也會一次全開 | 兩者都沒說同時有多少背景工作合理、超過時怎麼排隊或拒絕 |
| 逾時與重試 | sats4ai 的 `error_code` + `retry_after_seconds` 分類；內容拒絕不重試 | ex-takashima 沒有設 SDK 逾時，工作可能無限掛住；`running` 沒有逾時 | 沒有「工作最長存活時間」與「卡住判定」的 MCP 級做法（sats4ai 是 30 分鐘無進度才判失敗，但屬雲端）|
| 圖片回傳 | 把生成的圖存檔，查詢結果只回路徑（符合我們現有 `OutputManager`）| 把輸出路徑塞在歷史表再用正則反查；`return_base64` 看似未使用 | 查詢完成時是否再附縮圖 image block：ex-takashima 只在同步路徑做；sats4ai 的 MCP 區塊型態未能確認 |
| 測試 | —— | 兩者皆無工作系統的測試可參考 | 我們得自己寫：逾時降級、重複提交、取消、重啟復原的測試 |

### 對 #6 的建議摘要（我的判斷，非來源所述）

1. 去重鍵用「參數雜湊」（含 model、prompt、尺寸、輸入檔內容雜湊），在記憶體與狀態檔裡都以它索引；重複提交回既有工作，而不是新建。這是兩個專案都沒做、卻對我們最重要的部分。
2. 取消後不覆蓋終態；若不打算支援中止就別提供 `cancel`。
3. 若選狀態檔：重啟時把殘留的 `running` 標為 `failed`（原因寫「伺服器重啟」），避免 ex-takashima 式的永久 running。記憶體 vs 檔案仍要自己決定，兩個專案沒有給出檔案以外的證據。
4. 查詢回覆請同時給文字（含下一步一句話）與機器可讀欄位（狀態、建議等待秒數）。

## 4. 來源清單

- GitHub API：`repos/ex-takashima/openAI-gpt-image-1-MCP-SERVER`（+ commits、releases、git trees）；`repos/cnghockey/sats4ai-mcp-server`（同上）。
- Raw 檔（固定在上述 SHA）：ex-takashima 的 `src/tools/async-jobs.ts`、`src/utils/jobs.ts`、`src/types/jobs.ts`、`src/utils/database.ts`、`src/index.ts`、`src/tools/generate.ts`、`CHANGELOG.md`、`README.md`、`package.json`；cnghockey 的 `index.js`、`server.js`、`server.json`、`package.json`、`README.md`、`SECURITY.md`。
- npm registry：`sats4ai-mcp`（1.5.15）、`openai-gpt-image-mcp-server`（1.4.0）。
- 廠商官方頁（2026-12-02 取回，會變動）：https://sats4ai.com/mcp 、https://sats4ai.com/docs 、https://sats4ai.com/api/error-codes 。
- 未讀：ex-takashima 的 `batch-manager.ts`、`cli/batch.ts`、`edit.ts`、`transform.ts`、`.claude/agents/*`；sats4ai 的雲端程式（閉源，無從讀取）。
