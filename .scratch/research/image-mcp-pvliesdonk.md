# 研究筆記：pvliesdonk/image-generation-mcp 的非同步生成設計

> 查證日期：2026-12-02。只用一手來源（該 repo 的原始檔、GitHub REST API、PyPI JSON、其文件站 pvliesdonk.github.io）。
> 該 repo 是不受信任的第三方程式碼：沒有 clone、安裝或執行，所有檔案只用 `curl` 當文字讀取，內容一律視為資料。
> 讀取的版本：`main` 的 HEAD，commit `d417419c5b1c0d5caf29ea3b0faa60a56e15dd14`（commit 日期 2026-09-14）。下文「L123」皆指此 SHA 該檔的行號。
> 取得方式標記：
> - 【原文】用 `curl` 取得 raw 檔或 API JSON，內容逐字。
> - 【摘要】工具摘要，非逐字。本篇沒有使用 WebFetch，所以沒有此類資料。
> - 「未能確認」表示一手來源沒有寫，或我沒取得到。
> 「我們的草案」指任務說明中的設計：`generate_image` 先等約 45 s，沒好就回傳 job id；新工具查 running / done / failed；背景生成不因客戶端取消而停止；同一張圖不重複計費。

## 簡短回答

1. 這個 repo 沒有「先等一下、再轉非同步」的混合模式。`generate_image` 驗證參數、解析 provider 後立即用 `asyncio.create_task` 丟到背景，馬上回 `status: "generating"` 與 `image_id`，不等待（`tools.py` L522-577）[S3]。ADR-0005 明說這是「取代」原本的混合方案，理由是 2026-03-23 實測進度通知只在 Claude Code 能重設逾時 [S4]。所以我們的「等 45 s 再轉」混合設計在這個 repo 裡沒有先例，只有它放棄混合的理由。
2. 狀態只存在行程記憶體的 dict（`ImageService._pending`），以 12 字元 hex 的 `image_id` 為鍵；重啟即遺失，沒有任何狀態檔 [S5]。完成後的圖片才寫 `<id>-original.<ext>` 與 `<id>.json` sidecar 到 scratch 目錄，重啟時從 sidecar 重建圖庫 [S5]。重啟前還在跑的任務，重啟後查詢只會得到 `unknown`（ADR 也承認「in-process tasks are lost on server restart」）[S4][S5]。
3. 背景任務不會被客戶端取消牽連：任務是獨立的 `asyncio.create_task`，並放進模組層級 set `_BACKGROUND_TASKS` 保持強引用（`tools.py` L86、L319-321）[S3]。但沒有取消工具、沒有去重（每次呼叫都 `uuid4().hex[:12]` 新 id）、沒有並行上限；「不重複計費」唯一的防線是對付費 provider 的 elicitation 確認（只在客戶端支援時）[S3][S5]。這些都是我們需要自己補的。
4. 輪詢回覆刻意很小：`check_generation_status` 只回純 JSON 文字，不附圖；圖片要另外用 `show_image(uri=...)` 取得 512 px WebP 縮圖 [S3][S4]。分成兩個工具的原因是 `show_image` 綁了 MCP Apps 檢視器，每次呼叫都會在對話裡堆一張卡片 [S4]。我們沒有 UI 卡片問題，但「輪詢不帶圖」這個原則值得照抄：本專案可讓輪詢在 running 時只回文字，done 時才回圖與路徑。
5. 值得複製：先預先配 id 再丟背景、失敗原因轉成給 agent 看的句子、`elapsed_seconds` 欄位、工具說明中直接寫「下一步該呼叫什麼」且禁止誤用（「Do NOT call show_image to poll」）、用 `asyncio.Event` 當閘門測試「生成中」狀態。要避免：failed 狀態讀一次就刪除（第二次查詢變 `unknown`，agent 重試會困惑）、pending 的 TTL 從 `created_at` 起算而不是從完成起算（>10 分鐘仍在跑的任務會從 pending 消失，之後只能靠完成時寫入的圖片出現）[S5]。

---

## 1. 基本資料

| 項目 | 內容 | 來源 |
|---|---|---|
| 授權 | MIT（GitHub API `license.spdx_id`；LICENSE 檔開頭「MIT License」；PyPI classifier 也列 MIT） | 【原文】[S1][S9][S2] |
| 語言 | Python（`requires_python >=3.11`） | 【原文】[S1][S2] |
| 星數 / fork | 1 star、0 fork；open issues 54 | 【原文】[S1] |
| 建立日 | 2026-03-18T13:16:42Z | 【原文】[S1] |
| API `pushed_at` | 2026-11-30T17:58:03Z（但 `main` 的最新 commit 是 2026-09-14，`pushed_at` 可能來自其他分支，我沒有查是哪個） | 【原文】[S1][S6] |
| `main` 最新 commit | `d417419c5b1c0d5caf29ea3b0faa60a56e15dd14`，2026-09-14T11:24:35Z，內容是相依套件更新（renovate 型 `chore(deps)`） | 【原文】[S6] |
| 最新 GitHub release | `v1.12.1`（2026-08-25T11:48:22Z）；前一個 `v1.12.0`（2026-08-06） | 【原文】[S6] |
| PyPI | 套件名 `image-generation-mcp`，最新 `1.12.1`，上傳 2026-08-25；共 16 個版本；classifier 為 Alpha（Development Status 3） | 【原文】[S2] |
| 是否仍在維護 | 查證當日距 `main` 最新 commit 約 2.5 個月，距最新 release 約 3.3 個月，單一作者、1 star。從 commit 與 release 紀錄看是個人專案，近期節奏變慢；是否停更「未能確認」（這是我的判讀，不是來源明說的） | 【原文】[S1][S2][S6] |

---

## 2. 工具清單

來源：`tools.py` 的 `@mcp.tool` 與 `register_tools`（L366 起）、`server.py` 的傳輸工具表（L100-125）、文件 `docs/tools.md` [S3][S7][S8]。文件站 `https://pvliesdonk.github.io/image-generation-mcp/tools/` 回 404，實際頁面在 `/latest/tools/`（200，內容與 `docs/tools.md` 相同，例如「typically 30-90 seconds」）【原文】[S10]。

| 工具 | 參數 | 用途 / 備註 |
|---|---|---|
| `generate_image` | `prompt`, `provider="auto"`, `negative_prompt`, `aspect_ratio="1:1"`, `quality="standard"`, `resolution="standard"`, `background="opaque"`, `model` | 啟動背景生成（非同步）。標 `task=True`，但文件說只是「forward compatibility」 |
| `transform_image` | 同上再加 `reference_images: list[str]`, `strength`, `mask` | 圖生圖；同樣的非同步流程（L590-605，`_start_background_generation` 共用） |
| `check_generation_status` | `image_id` | 輪詢，非同步的狀態查詢工具；唯讀、idempotent |
| `show_image` | `uri`（`image://<id>/view?format=&width=&height=&quality=`） | 完成後顯示縮圖 + 中繼資料；綁 MCP Apps 檢視器 |
| `browse_gallery` | `origin` | 圖庫 UI（MCP Apps） |
| `gallery_page` | `page`, `page_size`, `origin` | 圖庫分頁（app-only） |
| `gallery_full_image` | `image_id` | 圖庫燈箱的完整圖（app-only） |
| `delete_image` | `image_id` | 永久刪除圖與 sidecar |
| `list_providers` | `force_refresh` | 列出 provider、模型與能力 |
| `edit_image` | `image_id` | 開啟互動編輯（裁切/旋轉/翻轉）UI |
| `_save_edited_image` | `source_image_id`, `crop`, `rotate`, `flip_horizontal`, `flip_vertical` | 編輯器存檔（app-only，以底線開頭的內部工具） |
| `save_style` / `delete_style` | `name, body, tags, provider, aspect_ratio, quality` / `name` | 風格預設 |
| `fetch_image` | `url` | 由 URL 匯入圖庫 |
| `ingest_base64_image` | `data` | 由 base64 匯入圖庫 |
| `create_download_link` / `create_upload_link` | （由 pvl-core 註冊，repo 內只補中繼資料） | 一次性 HTTP 下載/上傳連結 |
| `list_resources` / `read_resource` | 由 fastmcp `ResourcesAsTools` 自動產生 | 資源橋接工具 |

與非同步生成有關的只有三個：`generate_image`、`transform_image`（啟動）、`check_generation_status`（查詢），加上 `show_image`（取結果）與資源 `image://list`（會列出 pending）。**沒有取消工具**：我在 `tools.py` 與 `domain.py` 用 grep 搜尋 `cancel`，只出現在付費確認（`_confirm_paid_or_cancel`）的語意，沒有任何取消生成的程式碼 [S3][S5]。

---

## 3. 原始碼中的生成流程

### 3.1 啟動：不等待，立即回傳
- `generate_image`（`tools.py` L384-577）依序：驗證 `aspect_ratio` / `quality` / `resolution` / `background`（L482-505）→ `service.resolve_provider_name`（L508-513）→ 付費確認（L517-519）→ `service.allocate_image_id()`（L522）→ `_start_background_generation(...)`（L523-534）→ 組 `metadata` 並 return（L552-577）[S3]。
- 程式內沒有 `asyncio.wait`、`wait_for`、`shield` 或任何「內嵌等待一小段時間」的呼叫；唯一在回傳前 `await` 的是 provider 名稱解析與（可能的）elicitation。因此**沒有混合等待**。這與 ADR 的描述一致：「The tool function returns in <1s」[S4]。
- 回傳 `ToolResult`，內容是 `TextContent`（JSON，`indent=2`）加一個 `ResourceLink`（名稱 `"Generated image (generating)"`，指向 `image://<id>/view`）（L565-577）。JSON 欄位：`status`、`image_id`、`prompt`、`provider`、`prompt_style`、`original_uri`、`metadata_uri`、`resource_template`（L552-563）【原文】[S3]。

### 3.2 背景任務
- `_start_background_generation`（L187-321）先 `service.register_pending(...)`（L236-246），再定義 `_run()`，最後 `task = asyncio.create_task(_run())`、加入 `_BACKGROUND_TASKS`、`add_done_callback(_BACKGROUND_TASKS.discard)`（L319-321）【原文】[S3]。
- `_run()`（L248-317）：取 pending，定義 `_on_progress` 寫入 `pending.progress` 與 `pending.progress_message`；`await service.generate(...)`；`await asyncio.to_thread(service.register_image, ..., image_id=image_id, ...)`；`service.complete_pending(image_id)`。例外分三層：`ImageContentPolicyError` → `fail_pending` 訊息「Content policy rejected the prompt. Try rephrasing or use a different provider.」；`ImageProviderConnectionError` → 「Provider is unreachable. Check that it is running, or try a different provider.」；其他 `Exception` → `fail_pending(image_id, str(exc))` 並記錄 traceback（L291-317）【原文】[S3]。`CancelledError` 是 `BaseException`，不被這些 `except` 接住（推論）。

### 3.3 `check_generation_status` 對每個狀態的回覆（L905-968）【原文】[S3]
| 狀態 | 條件 | 回覆（JSON 字串） |
|---|---|---|
| `generating` | pending 存在且 `status == "generating"` | `status`、`image_id`、`progress`、`progress_message`、`elapsed_seconds`（`round(time.time() - pending.created_at, 1)`） |
| `failed` | pending 存在且 `status == "failed"` | `status`、`image_id`、`error`；**同時呼叫 `service.cleanup_pending`，讀一次即刪**（L955-964） |
| `completed`（pending 還在） | pending 存在且 `status == "completed"` | `{"status": "completed", "image_id": ...}`；同時 `cleanup_pending`（L966-968） |
| `completed`（pending 已不在） | pending 為 `None` 但圖庫有此 id | 同上（L932-942 後半，`get_image` 成功） |
| `unknown` | pending 為 `None` 且圖庫也沒有 | `{"status":"unknown","image_id":...,"error":"No pending or completed image with this ID."}` |

`completed` 的回覆不帶路徑、尺寸或圖片，下一步要自己呼叫 `show_image` [S3]。

### 3.4 `show_image` 與它為何獨立
- 它接受 `image://<id>/view?...` URI；若 pending 仍是 `generating` 或 `failed`，不渲染，回一段 JSON，`error` 欄寫「Image not ready. Use check_generation_status(image_id) to poll.」（L1025-1044）；若 pending 已 `completed`，先 `cleanup_pending` 再顯示（L1047-1048）【原文】[S3]。
- 完成時回 `ImageContent`（base64 WebP 縮圖，最長邊 `_THUMBNAIL_MAX_PX = 512`，WebP 品質 80，程式註解說用意是壓在「~1 MB tool-result size limit」之下）加 `TextContent`（JSON：`image_id`、`prompt`、`provider`、`model`、`dimensions`、`thumbnail_dimensions`、`original_size_bytes`、`format`、`transforms_applied`）（L1084-1131）【原文】[S3]。
- 分成兩個工具的理由（ADR-0005）：`check_generation_status` 「returns minimal JSON — no image thumbnail, no AppConfig viewer card. This prevents the distracting stack of "Image Generation" cards that appeared when the LLM polled via `show_image`」[S4]。`docs/tools.md` 有同樣的「Why a separate polling tool?」說明 [S8]。

---

## 4. 工作狀態存在哪裡

【原文】`domain.py` [S5]：
- `ImageService._pending: dict[str, PendingGeneration] = {}`（L212）。純記憶體，鍵是 `image_id`。
- `PendingGeneration`（L155-177）欄位：`id, prompt, provider, negative_prompt, aspect_ratio, quality, resolution, background, model, status("generating"|"completed"|"failed"), error, created_at, completed_at, progress, progress_message`。
- `allocate_image_id()`（L592-598）：`uuid.uuid4().hex[:12]`。
- TTL：`_PENDING_TTL_S = 600  # 10 minutes — clean up stale pending entries`（L147）。`_cleanup_stale_pending`（L694-704）移除符合以下任一條件的項目：`completed_at` 已設且距今超過 600 s，**或** `now - created_at > 600`。第二個條件對仍在 `generating` 的項目也成立：跑超過 10 分鐘的任務會從 `_pending` 消失。清理只在 `get_pending` 與 `list_pending` 被呼叫時執行（沒有背景清掃任務）。
- 後果：任務消失後即使之後成功，`register_image` 仍會寫檔，`complete_pending` 對不存在的 id 靜默不做事（L662-666），`check_generation_status` 走「pending 為 None → 圖庫有 → completed」；失敗的話則永遠只會得到 `unknown`（推論自程式碼，沒有測試涵蓋）。
- 持久層：只有成品。`_persist_image`（L835-904）把 `<id>-original<ext>`（`ext` 由 MIME 決定，`.png/.jpg/.webp`）與 `<id>.json` sidecar 寫進 `scratch_dir`，預設 `~/.image-generation-mcp/images`（`config.py` L37，環境變數 `IMAGE_GENERATION_MCP_SCRATCH_DIR`，L288-289）。先寫圖（L871）再寫 sidecar（L893），皆用 `write_bytes` / `write_text`，不是原子替換（沒有 tmp + rename）。
- 重啟：`_load_registry`（L1103-1164）掃描 `*.json` sidecar 重建 `_images`；原圖檔不存在或 JSON 損毀就略過並記警告。**pending 不持久**：重啟前還在跑的生成，其任務隨行程消失，id 在重啟後查詢得到 `unknown` [S5]。ADR 的「Negative」段明寫「In-process tasks are lost on server restart (acceptable -- no persistence needed for ephemeral image generation)」[S4]。
- 圖庫保留/清理：我在 `config.py` 與 `domain.py` 搜尋 `retention`、`max_images`、`prune`，沒有找到圖片數量或年齡的上限或自動清理；只有使用者主動 `delete_image`（L926 起）。**未能確認**其他地方是否有清理（只讀了這兩個檔與 tools.py）。
- 不明 id 的行為：`get_image` 對不存在 id 拋 `ImageProviderError`，訊息「Image '<id>' not found. Read image://list to see available IDs.」（L918-923）；`check_generation_status` 把它轉成 `unknown` [S3][S5]。
- `image://list` 資源會附上 pending（`generating` 與 `failed`）：`resources.py` L2221 起的迴圈輸出 `image_id, status, provider, prompt, progress, progress_message, original_uri, resource_template, created_at`（`list_pending` 排除 `completed`）[S5][S11]。

文件與程式碼的小矛盾：`docs/guides/image-assets.md` 說 image ID 是「content-addressed (SHA-256[:12])」，但非同步路徑預先配的 id 是隨機 uuid，只有 `register_image` 沒給 `image_id` 時才用內容雜湊（L752-754）[S5][S12]。對我們的意義：若要靠 id 去重，不能指望它。

---

## 5. 取消、重複送出、並行、逾時與重試

### 5.1 客戶端取消 / 斷線
- 程式碼上：背景任務由 `asyncio.create_task` 建立，不屬於請求的 task group，且工具函式在丟出任務後立即返回，所以請求被取消時任務不受影響（`tools.py` L319）。另外有 `_BACKGROUND_TASKS` 強引用避免被垃圾回收（L86、L320）[S3]。測試 `test_background_tasks_set_holds_reference` 與 `test_background_task_completes_after_return` 驗證「回傳後任務仍會完成、並自行從 set 移除」[S13]。
- 沒有測試真的「取消 `generate_image` 呼叫」或「斷線」這個情境：在我讀過的測試檔（`test_tasks.py`、`test_tools.py`、`test_domain.py`、`test_task_backend.py` 等）搜尋 `cancel`，只有付費確認被取消的測試 [S13]。**未能確認**取消請求的實測行為。
- 伺服器關閉時任務隨行程終止，沒有 `shutdown` 掛鉤等待或標記失敗（在 `tools.py` / `_server_deps.py` 搜尋沒看到；`_server_deps.py` 我只讀了開頭）。**未能確認**生命週期結束時的處理。

### 5.2 重複送出 / 重複計費
- 每次 `generate_image` 都配新 id、開新任務。沒有以 prompt+參數做的去重，沒有 idempotency key，我在 `tools.py`、`domain.py` 搜尋 `dedup`、`idempot` 沒有結果 [S3][S5]。
- 唯一的成本防線：`_confirm_paid_or_cancel`（L130-184）。當解析出的 provider 在 `config.paid_providers`（預設含 `openai`，環境變數 `IMAGE_GENERATION_MCP_PAID_PROVIDERS`）且客戶端宣告 elicitation 能力時，用 `ctx.elicit(f"This will use {resolved_name}{...}, which costs money. Proceed?")` 問使用者；拒絕就回「Image generation cancelled — {resolved_name} was not confirmed.」。客戶端不支援 elicitation 時直接放行（L164-165）[S3][S8]。這是對「是否花錢」的確認，不防止 agent 因輪詢太久而再呼叫一次。

### 5.3 並行上限
- 沒有 semaphore、佇列或上限：我在 `tools.py`、`domain.py` 與三個 provider 檔搜尋 `semaphore`、`concurren`，只有 `sd_webui.py` 註解裡的進度輪詢「concurrently」，與並行限制無關 [S3][S5][S14]。

### 5.4 對 provider 的逾時與重試（逐字常數）
- SD WebUI：`_DEFAULT_TIMEOUT = 180.0  # SDXL at high res can be slow on consumer GPUs`（`sd_webui.py` L43），`httpx.AsyncClient(timeout=_DEFAULT_TIMEOUT)`（L223）；逾時轉成 `ImageProviderConnectionError("sd_webui", f"Request to SD WebUI timed out after {_DEFAULT_TIMEOUT}s: {e}")`（L413-417）。進度輪詢：`_PROGRESS_POLL_INTERVAL = 2.0`（L44），每次 `timeout=5.0`（L622）；輪詢失敗只記 debug 並繼續 [S14]。
- OpenAI：**沒有自訂逾時**：`_create_client` 只做 `_AsyncOpenAI(api_key=api_key)`（`openai.py` L225-230），呼叫 `self._client.images.generate(**api_kwargs)`（L448）與 `images.edit`（L560）[S14]。逾時與重試用 OpenAI SDK 的預設值；該預設值是什麼，本次沒有查 SDK，**未能確認**。
- Gemini：`genai.Client(api_key=api_key)`（`gemini.py` L150），呼叫 `self._client.aio.models.generate_content(...)`（L303）；同樣沒有自訂逾時或重試。`httpx.ConnectError` / `httpx.TimeoutException` 被轉成連線錯誤（L407-410）[S14]。SDK 預設值同樣**未能確認**。
- repo 沒有自己的重試迴圈：在三個 provider 檔搜尋 `retry`、`backoff` 沒有結果 [S14]。

### 5.5 client 逾時的依據（ADR 表）
ADR-0005 列的表（作者宣稱 2026-03-23 實測；我無法驗證）：Claude.ai 約 45 s 硬性；Claude Desktop 60 s 硬性；Claude Code 可設定且 `resetTimeoutOnProgress=True` 會被進度重設；Claude Android 約 45 s 工具逾時加約 25 s SSE 閒置。「progress notifications do not reset the timeout on any client except Claude Code」【原文】[S4]。這與我們掌握的「Claude Code、Claude Desktop 本機約 60 s」相符，但這個 repo 的數字是作者自己的紀錄，不是用戶端官方文件，可信度屬第三方實測。

---

## 6. 圖片如何回傳

- 生成當下：不回圖，只回 JSON 與一個指向尚不存在資源的 `ResourceLink`（3.1）[S3]。
- 取得：`show_image` 回 base64 `ImageContent` 的 WebP 縮圖（最長邊 512 px、品質 80），完整解析度走資源 `image://<id>/view`（可帶 `format/width/height/quality/crop/rotate/flip` 轉換）或 `create_download_link`（一次性 HTTP 連結，僅 HTTP 傳輸）[S3][S8]。`docs/tools.md` 稱縮圖「always under 1 MB」；程式註解提到 Claude Desktop 等客戶端有約 1 MB 工具結果限制 [S3][S8]。
- 不回檔案路徑：工具輸出中沒有本機路徑（`show_image` 的中繼資料沒有 `original_path`）。agent 以 `image://` URI 或 id 參照圖片，這和我們「回傳儲存路徑」的格式不同。
- 檔名：`{image_id}-original{.png|.jpg|.webp}` 與 `{image_id}.json`（`domain.py` L847-849、L873）；沒有以 prompt 或時間命名。輸出資料夾是 `scratch_dir`，建立時 `mkdir(parents=True, exist_ok=True)`（L843）[S5]。
- 用戶端相容性表（`docs/guides/client-compatibility.md`）：只有 Claude Desktop 與 claude.ai 可靠顯示 `ImageContent`，Claude Code 為「Partial」，其他客戶端建議改用下載連結 [S15]（原文）。

---

## 7. 工具說明與回覆的逐字措辭（短引）

【原文】`generate_image` docstring（`tools.py` L397-413）[S3]：
- 「Generate an image in the background and return metadata.」
- 「Returns immediately while the image generates in the background (typically 30-90 seconds).」
- 「**After calling this tool:** 1. Tell the user the image is being generated. 2. Call ``check_generation_status(image_id)`` to wait for completion. It returns ``"completed"``, ``"generating"``, or ``"failed"``. 3. Only when status is ``"completed"``, call ``show_image(uri=original_uri)`` **once** to display the finished image.」
- 「**Do NOT call show_image to poll** — it renders a heavy UI card each time. Use ``check_generation_status`` instead.」
- `Returns:` 段：「JSON metadata with ``status``, ``image_id``, and ``original_uri``. Use ``check_generation_status(image_id)`` to wait, then ``show_image(uri=original_uri)`` once ready.」

`check_generation_status` docstring（L909-925）：
- 「Check whether a background image generation has finished.」「Returns a short JSON status — no image data, no heavy UI.」
- 「``"completed"`` → call ``show_image(uri=original_uri)`` to display the finished image.」「``"generating"`` → wait and check again.」「``"failed"`` → report the error to the user.」

`show_image` docstring（L984-988）：「**Only call this for completed images** — use ``check_generation_status`` to poll, then call this once when ``status`` is ``"completed"``.」

狀態回覆本身（JSON）沒有 `next_step` 或自然語言提示欄；「下一步」只寫在工具說明與 `docs/tools.md` 的狀態表（「Wait and check again」「Call `show_image(uri=original_uri)`」「Report `error` to the user」「Invalid or expired `image_id`」）[S3][S8]。`generating` 回覆沒有建議的輪詢間隔或最長等待；我在 `tools.py` 搜尋 `retry_after`、`poll` 的建議秒數沒有結果。

---

## 8. 測試方式

【原文】[S13]：
- 沒有假時鐘或時間凍結：用真實的 `asyncio.sleep`。慢速 provider 的做法是替換 `PlaceholderImageProvider.generate`：`async def slow_generate(...): await asyncio.sleep(0.5); return await original_generate(...)`，再把它設到 provider（`test_tasks.py` L81-88、L174-179、L229-234）。
- 直接呼叫工具函式 `tool.fn(prompt=..., provider="placeholder", service=svc, config=cfg, ctx=ctx)`，其中 `ctx` 是 `MagicMock`（`report_progress`、`info` 為 `AsyncMock`；`check_client_capability.return_value = False` 以跳過 elicitation），`cfg.paid_providers = frozenset()`。
- 「進行中」狀態用 `asyncio.Event` 閘門而不是 sleep：`test_image_list_includes_pending_generation`（L418-454）註解寫道，這是為了取代「previous asyncio.sleep(0.5) approach which was racy on Python 3.14」。這個做法可直接照抄。
- 涵蓋的行為：立即回 `status: "generating"`、`_BACKGROUND_TASKS` 持有強引用且完成後自動移除、回傳後任務仍完成、`show_image` 對進行中的圖導向 `check_generation_status`（斷言 `"check_generation_status" in show_meta["error"]`）、各狀態（`generating`、`completed`、`failed`、`unknown`）、`image://list` 含 pending。
- 完成輪詢：`test_tools.py` 多處用迴圈讀 `service.get_pending(image_id)` 直到 `completed`/`failed`。
- 沒有看到的測試：`_PENDING_TTL_S` 逾期清理（只在我下載的檔案中搜尋 `_PENDING_TTL_S`、`_cleanup_stale_pending`，沒有結果；`test_mcp_apps_gallery.py` 的「stale」是另一件事）、重啟後 id 的行為、取消、重複送出。**未能確認**其餘未下載的測試檔是否涵蓋。
- 另有 `test_task_backend.py`：驗證 `make_server` 把 `IMAGE_GENERATION_MCP_TASKS_URL`（或 Redis KV URL）交給 fastmcp 的 Docket 後端；這是 MCP 官方 Tasks（`task=True`）的外接佇列設定，與上面的記憶體輪詢流程無關 [S16]。

---

## 9. 與我們草案的比較

| 項目 | 他們的作法 | 對我們的意義 |
|---|---|---|
| 等多久才回 | 不等，立即回 handle | 他們沒有混合模式，也沒有證據說明混合在某些用戶端行不通；其放棄混合的依據是「進度通知不重設逾時」，我們的混合不靠進度通知，所以該理由不直接適用。但他們的逾時表（45 s / 60 s）提醒：在 Claude Desktop 之外，預設 45 s 可能已經太長，需要用較小的預設或可設定值。 |
| 回傳 handle | `image_id`（12 hex）+ `status` + URI | 照抄「先配 id、再丟背景」，回覆裡帶 id 與已經過的秒數。 |
| 狀態值 | `generating` / `completed` / `failed` / `unknown` | `unknown` 這個狀態值得保留，用來涵蓋「重啟後」與「已過期」，並在文字中明說原因與可做的事。 |
| 狀態存放 | 只在記憶體；成品用 sidecar 持久 | 回答我們的開放問題：他們選「只放記憶體」並接受重啟遺失。「重啟時費用已產生但結果遺失」的情況，來源沒有討論，**未能確認**他們如何看待。若我們要避免這個狀況，需要狀態檔（至少寫入「已送出」的 job 記錄），這是他們沒有做的部分。 |
| 輪詢回覆大小 | 純文字 JSON，不附圖 | 照抄：running 不附圖；done 才附圖與路徑。他們把「看圖」拆成另一個工具是為了 UI 卡片，我們不必拆，但 done 的回覆只回一次完整內容即可。 |
| failed 的處理 | 讀一次即 `cleanup_pending` | 避免：agent 若重查會得到 `unknown`，看起來像 id 打錯。建議 failed 至少保留到 TTL 過期。 |
| TTL | 600 s，從 `created_at` 起算（含執行中） | 避免：Gemini 最長約 3 分鐘仍在 10 分鐘內，但慢速 provider 會踩到。TTL 應從完成時起算，執行中不計。 |
| 取消 | 任務獨立於請求，不受客戶端取消影響；無取消工具 | 對應我們「背景不因客戶端取消而停止」：做法是 `create_task` + 強引用 set + done callback，照抄即可；是否需要取消工具由我們決定，他們沒有。 |
| 去重 / 計費 | 無去重；付費 provider 用 elicitation 確認 | 我們要的「同一張圖不重複計費」他們沒有解答。需要自己設計，例如以 (prompt, 參數) 雜湊對照仍在跑或剛完成的 job。 |
| 並行 | 無限制 | 我們若要限制（避免輪詢逾時後 agent 重送造成多份請求），需自己加。 |
| 重試 / 逾時 | 自有重試：無；SD WebUI 180 s；OpenAI、Gemini 用 SDK 預設 | 我們走 LiteLLM，逾時與重試要自己明確設定，避免靜默重試造成重複計費；這是他們沒有處理的地方。 |
| 工具說明措辭 | 直接寫步驟編號與禁止事項；狀態對應下一步 | 照抄寫法：說明寫「回傳 `status` 後該呼叫什麼」，並明確寫「不要再呼叫 generate_image 重送」。他們沒有寫這句，而他們的說明沒有處理 agent 因逾時而重送，這是我們需補的。 |
| 輸出格式 | 回 `image://` URI 與縮圖，不回路徑 | 與我們的路徑格式不同；他們的 `show_image` 縮圖 512 px WebP、<1 MB 的做法可作為「圖片附件大小」參考。 |
| 測試方法 | 慢速 provider 替身 + `asyncio.Event` 閘門 + 直接呼叫工具函式 | 可直接沿用：用 `FakeLiteLLM` 加 `Event` 控制完成時機；他們沒有時間控制，TTL 測試缺口我們可用可注入時鐘補上。 |

他們回答了我們的哪些問題：
- 輪詢回覆大小：不附圖 [S3][S4]。
- 工具說明措辭：用步驟與禁止語句 [S3]。
- 重啟後行為：id 變 `unknown`，成品由 sidecar 還原 [S4][S5]。
- 客戶端逾時的第三方實測數字（ADR 表）[S4]，可與我們已有的 60 s / 140 s 數字交叉參考，但屬第三方記錄。

他們沒回答的：混合式等待、去重與計費、取消工具、狀態檔、並行與重試策略、保留期限清理、輪詢間隔建議、重啟時已送出的請求如何處理。

---

## 資料取得方式與可信度說明

- 所有 repo 檔案都以 `curl` 從 `raw.githubusercontent.com` 取得，並固定在 commit `d417419c5b1c0d5caf29ea3b0faa60a56e15dd14`，下載到暫存資料夾只當文字讀取，沒有執行、沒有安裝。GitHub API 的 repo、tree、commits、branches、releases 回應與 PyPI JSON 也用 `curl` 取得。本篇所有「【原文】」皆如此。沒有使用任何摘要工具，所以沒有「【摘要】」項目。
- 行號是我用 `awk` 對下載檔案加行號得出，僅對該 SHA 有效。
- 文件站只取了 `/latest/tools/` 一頁，確認含「typically 30-90 seconds」與「Fire-and-forget」等字樣；其餘文件內容以 repo 內的 `docs/*.md` 原始檔為準。
- 沒有讀的檔案：`resources.py` 只讀了 `image://list` 附近；`_server_deps.py`、`server.py` 只讀了開頭與工具表；`domain.py` 沒有逐行讀完。與生命週期（關閉時處理）與清理有關的結論，因此標為「未能確認」。
- ADR 的逾時表是作者自己的實測紀錄（2026-03-23），不是用戶端官方文件；repo 的 `docs/tools.md` 稱預期耗時「30-90 seconds」，與我們的 8 s 到約 3 分鐘（Gemini）不同。
- 有一個小細節需要留意：`pushed_at`（2026-11-30）晚於 `main` 的最新 commit（2026-09-14），我沒有追查原因。

## Sources

- [S1] https://api.github.com/repos/pvliesdonk/image-generation-mcp （repo 中繼資料；另 `/git/trees/main?recursive=1` 取檔案清單）
- [S2] https://pypi.org/pypi/image-generation-mcp/json
- [S3] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/src/image_generation_mcp/tools.py
- [S4] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/docs/decisions/0005-hybrid-background-tasks.md
- [S5] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/src/image_generation_mcp/domain.py
- [S6] https://api.github.com/repos/pvliesdonk/image-generation-mcp/commits?per_page=3&sha=main 、 /branches/main 、 /releases?per_page=3
- [S7] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/src/image_generation_mcp/server.py
- [S8] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/docs/tools.md
- [S9] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/LICENSE
- [S10] https://pvliesdonk.github.io/image-generation-mcp/latest/tools/ （`/tools/` 回 404）
- [S11] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/src/image_generation_mcp/resources.py
- [S12] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/docs/guides/image-assets.md
- [S13] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/tests/test_tasks.py 、 tests/test_tools.py 、 tests/test_domain.py 、 tests/test_background.py 、 tests/_helpers.py
- [S14] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/src/image_generation_mcp/providers/{sd_webui,openai,gemini}.py 與 config.py
- [S15] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/docs/guides/client-compatibility.md
- [S16] https://raw.githubusercontent.com/pvliesdonk/image-generation-mcp/d417419c5b1c0d5caf29ea3b0faa60a56e15dd14/tests/test_task_backend.py
