# 多供應商圖像 MCP 伺服器研究

讀取日期：2026-12-02。來源只用各專案的 repo 原始檔（GitHub API / raw）與 PyPI JSON，沒有 clone、安裝或執行任何東西，第三方內容一律當資料讀。

標記：**（原文）** 是逐字引用；其餘是摘要；來源沒寫的寫「未能確認」。

## 0. 先看結論

- 6 個專案裡，只有 **mmodal-mcp** 是 LiteLLM 架構，與我們最像，但它在 PyPI 上沒有登記原始碼網址，這次只讀得到 PyPI README，沒讀到程式碼。
- **merlinrabens/image-gen-mcp-server 已改名**為 `shipdeckai/image-gen`，現在的 main 只剩網站，程式碼已搬到別的 repo（`shipdeckai/claude-skills`，不在這次範圍）。為了回答問題，改讀同一個 repo 在 MCP 時代的歷史 commit（見 §3），不是換成別的專案。
- 沒有任何一個專案做「工作 ID + 輪詢」。慢生成都是在單次呼叫裡等，靠逾時設定解決。只有 mcp-imagenate 在文件上明講慢（Reve 40-80 秒、影片 1-2 分鐘），並叫外層設逾時。
- 遮罩（mask）只有 image-gen-mcp-server（歷史版）真的做了跨供應商分流；其他專案不支援或只支援 OpenAI。

## 1. 專案基本資料

| 專案 | 授權 | 語言 | 星數 | 最後 commit / 版本 | 讀取的 SHA |
|---|---|---|---|---|---|
| lansespirit/image-gen-mcp | README 寫 MIT，但 repo 沒有 LICENSE 檔，GitHub 偵測授權為空 | Python | 70 | 2026-04-25；只有 release v0.1.0（2025-09-05） | `63bdb6ade98e6483237c3365546cc8263d11d02d` |
| merlinrabens/image-gen-mcp-server（現為 shipdeckai/image-gen） | MIT | main 無原始碼；歷史版為 TypeScript | 9 | main 最後 2025-12-29；只有 release `showcase-v1` | main：`59880cf345a9de5ea001868d6ac132ea12c575ec`；原始碼：`71c5f522f380c60cdc73618e054b861f95e0eb2d`（v1.3.11，2025-09-30） |
| mimo-3/mcp-imagenate | MIT | TypeScript | 17 | 2026-11-06（pushed 2026-11-13）；沒有 GitHub release，package.json 版本 0.11.0 | `a3d67cfa9f9167ab2b85ec080d5c66d1a1a80bf1` |
| mmodal-mcp（PyPI） | MIT（PyPI 中繼資料） | Python | 無 repo 可查 | 0.8.5，2025-11-07 | 只讀 PyPI README，沒讀程式碼 |
| shinpr/mcp-image | MIT | TypeScript | 197 | 2026-11-13；release v0.19.0（2026-11-05） | `564289c6d2b6250109abccab13c0e084649ef95e` |
| qhdrl12/mcp-server-gemini-image-generator | MIT | Python | 34 | 2026-03-15；沒有 release | `398037c39eae698f3cb0b306a7206746931d146e` |

備註：
- qhdrl12 只支援 Gemini，不是多供應商，只拿來當反例與對照。
- shinpr 與 mcp-imagenate 是 Node 專案（需要 Node 22），與我們語言不同，只借設計想法。

## 2. lansespirit/image-gen-mcp

**工具（摘要，見 `server.py`）**：`generate_image`、`edit_image`、`list_available_models`、`health_check`、`server_info`；另有 MCP resources（`generated-images://{id}`、歷史、儲存統計、模型資訊）與十多個 prompt 範本。

**慢生成 / 逾時**：沒有工作 ID、輪詢或進度回報。每個供應商有自己的逾時與重試設定：OpenAI `timeout` 預設 30.0 秒，Gemini 預設 300.0 秒，`max_retries` 預設 3（`config/settings.py`）。`.env.example` 把兩者都寫成 300.0。有伺服器端限流 `rate_limit_rpm` 預設 50。逾時值要靠使用者自己調；OpenAI 預設 30 秒對大圖偏短（推論，原始碼沒說原因）。

**模型 / 供應商選擇**：`generate_image` 有 `model` 參數（如 `gpt-image-2`、`imagen-4`）；預設模型在設定檔 `IMAGES__DEFAULT_MODEL`。模型能力放在 `resources/models/*.json`，`list_available_models` 可在執行時查詢。工具描述說「Parameter availability depends on the selected model」（原文，README）。

**設定風格**：環境變數，pydantic-settings 的巢狀分隔符 `__`，例如 `PROVIDERS__OPENAI__API_KEY`、`PROVIDERS__GEMINI__TIMEOUT`、`IMAGES__DEFAULT_MODEL`。也可用 `--config` 指向 `.env`。

**編輯 / 遮罩**：
- `edit_image` 收 base64（或 data URL）的 `image_data` 和選用的 `mask_data`，不收檔案路徑。agent 要自己把圖轉成 base64，很吃 token。
- 實作只走 OpenAI（`image_editing.py` 啟動時檢查必須有 OpenAI 設定；呼叫 `openai_client.edit_image`，模型取 `settings.images.default_model`）。
- Gemini 的 `edit_image` 直接丟錯：「Image editing is not yet supported by Gemini provider」（原文，`providers/gemini.py`），錯誤碼 `FEATURE_NOT_SUPPORTED`。
- 另外，`edit_image` 的工具描述寫「multiple AI models (OpenAI, Gemini, etc.)」，實作卻只有 OpenAI；README 的功能列表則寫「Image Editing (OpenAI models)」。描述與實作不一致，agent 會被誤導。
- 若預設模型被設成 Imagen，編輯仍會拿該模型名去呼叫 OpenAI（從程式推得，未實測）。

**錯誤**：驗證失敗用 `ValueError`；供應商錯誤是 `ProviderError`，帶 `error_code`（如 `UNSUPPORTED_MODEL`、`INVALID_RESPONSE`、`GENERATION_FAILED`、`EDITING_FAILED`）。工具層 `except Exception: log; raise`，由 FastMCP 轉成錯誤結果。agent 看到的文字格式：未能確認。

**結果回傳**：回傳 dict，含 `task_id`、`image_id`、`image_url`（stdio 是 `file://`，HTTP 是 `http://.../images/{id}`，可設 `base_host`）、`resource_uri`、`metadata`。程式裡有註解「Build image URL instead of base64 data」（原文，`tools/image_generation.py`），所以實際不內嵌 base64，與 README 的「Dual Access: Immediate base64 data」不一致。`task_id` 只是識別碼，不能用來查進度。

**可借鏡**：
- 每個模型一個 JSON 能力檔，`list_available_models` 回傳給 agent。
- 圖片存檔後同時提供 resource URI。

**要避免**：
- 工具描述宣稱支援多供應商編輯，實作卻只有一家。
- 編輯只收 base64。
- 編輯不收 `model`，只吃全域預設，造成預設模型與編輯能力不符。
- 預設 OpenAI 逾時 30 秒。
- README 與程式碼不一致（授權檔缺、base64 說明）。

## 3. merlinrabens/image-gen-mcp-server（現 shipdeckai/image-gen，歷史版 v1.3.11）

**現況**：README 寫「The Image Gen plugin code has moved to shipdeckai/claude-skills.」「This repository now hosts only the landing page」（原文，HEAD README）。最後一個 commit 訊息還寫「Image-gen is a Claude Code plugin, not an MCP server」（原文）。以下是 `71c5f522...`（package 名 `@merlinrabens/image-gen-mcp`，版本 1.3.11）的內容，是 MCP 伺服器時代的最後可讀版本之一；在這之後同 repo 的版本號已到 2.x 且轉成外掛，我沒讀 2.x 的程式。

**工具（摘要，`src/index.ts`）**：`health.ping`、`config.providers`、`image.generate`、`image.edit`。9 個供應商：OpenAI、Stability、Leonardo、Ideogram、BFL、Fal、Clipdrop、Gemini、Replicate。

**慢生成 / 逾時**：沒有工作 ID。每個供應商請求用 `AbortController` 加逾時（`providers/base.ts` 的 `DEFAULT_TIMEOUT = 30000`，30 秒；Gemini 60 秒、BFL 90 秒是各自覆寫）。OpenAI 的 `createTimeout()` 看起來沒傳參數，所以是 30 秒（從 grep 結果推得，未逐行確認）。有指數退避與「可重試 / 不可重試」分類：`statusCode >= 500 || statusCode === 429` 或訊息含 `timeout` 就算可重試。README 還寫有 5 分鐘快取、每分鐘 10 次限流、舊圖 1 小時後自動清除（摘要）。

**模型 / 供應商選擇**：`provider` 參數可設 `auto`（用提示詞關鍵字判斷用途，如 logo、重文字、擬真）或指名；環境變數 `DEFAULT_PROVIDER=auto`。可重試錯誤時自動改用預設供應商當後備，並在 `warnings` 寫「Original provider X failed… Fell back to Y」（摘要）；`DISABLE_FALLBACK=true` 可關掉。

**設定風格**：只有環境變數，一個供應商一個 key 變數（`OPENAI_API_KEY`、`BFL_API_KEY` 等）。沒有任何真實供應商時啟動就失敗，不會偷偷用 MOCK。

**編輯 / 遮罩（本批最完整）**：`image.edit` 的 `baseImage` / `maskImage` 可以是 data URL、檔案路徑或 `file://`。自動選擇時只考慮「支援編輯」的供應商。
- OpenAI：用 multipart 把 mask 當 `mask` 欄位送出。看不到把「白色 = 編輯」轉成「透明 = 編輯」的程式，這個轉換是否存在：未能確認。
- Gemini：沒有遮罩參數，把遮罩當第二張圖，提示詞加上「Using the second image as a mask/guide, ...」（原文，`providers/gemini.ts`），沒有貼回原圖。無遮罩時回傳警告「Editing without mask - Gemini will intelligently detect areas to modify」（原文）。
- BFL：有遮罩就換模型 `flux-fill-pro`（填補），沒遮罩用 `flux-kontext-pro`；Kontext 用 `aspect_ratio` 而不是寬高。
- 供應商不支援編輯時訊息：「Provider X does not support image editing. Please use a provider that supports editing: OPENAI, STABILITY, BFL, or GEMINI.」（原文）。

**錯誤**：`catch` 後回傳 `isError: true`，內容是 JSON `{ error: message, tool: name }`。`ProviderError` 帶 `isRetryable`。

**結果回傳**：`image.generate` 回傳 `dataUrl`（base64）；超過約 5 MB 會存到磁碟並回傳路徑；`image.edit` 一律存檔回路徑。存檔位置可選 cwd 的 `.image-gen-mcp/`、系統暫存目錄或絕對路徑。檔名用 MD5 雜湊與時間。

**可借鏡**：
- 自動挑選時只列「有編輯能力」的供應商。
- 有遮罩時換成專用 inpainting 模型（BFL Fill 與 Kontext 之分）。
- 後備供應商要在 `warnings` 明說，不默默換。

**要避免**：
- 預設 30 秒逾時。
- 後備供應商取「全域預設」，不管該供應商有沒有該能力；程式沒檢查後備的編輯能力（從 `generate` 後備路徑推得，只看到生成路徑有後備）。
- Gemini 遮罩只當參考圖，沒有貼回，無法保證遮罩外不變。
- 大圖直接回 base64。
- 專案後來轉成外掛、改名、移除程式碼：依賴它的人會失效。

## 4. mimo-3/mcp-imagenate

**工具（摘要）**：`generate_image`；有 Google 金鑰時才註冊 `generate_video`（程式註解：「Registered only when a video-capable key is present, so hosts without one never see a tool that can only fail.」原文）。沒有獨立的編輯工具、沒有遮罩。

**慢生成 / 逾時**：
- 沒有工作 ID。FLUX 走 BFL 的非同步 API：送出後輪詢 `polling_url`，`maxAttempts = 60`、間隔 2000 ms，逾時丟「FLUX generation timed out after polling」（原文，`providers/flux.ts`）；輪詢網址有檢查必須是 BFL 網域（`assertBflUrl`）。
- Reve：`REQUEST_TIMEOUT_MS = 300_000`，逾時訊息「Reve did not respond within 300s」（摘要，`providers/reve.ts`）。README 寫「typically takes 40-80 seconds. Give any proxy or job runner in front of it a timeout of at least 120 seconds.」（原文）。
- 影片：README 說約 5 秒片長需 1 分鐘、10 秒需 2 分鐘；用 `interactionId` / `previousInteractionId` 延長片段（那是供應商的接續機制，不是工作輪詢）。
- OpenAI、Gemini 沒有專屬逾時設定：未能確認（用 SDK 預設）。

**模型 / 供應商選擇**：`model` 是友善名稱的列舉（`nano-banana-2`、`gpt-image-2.6-flare`、`flux-2-pro`、`reve-image` 等），列舉只包含「有金鑰的」模型；預設模型也依金鑰決定。README 的模型名稱我沒法對照官方文件核實，照搬為摘要。

**設定風格**：只有環境變數，每供應商兩個別名（如 `GEMINI_API_KEY` 或 `NANO_BANANA_API_KEY`，後者優先）；`NANO_BANANA_OUTPUT_DIR` 設了就把輸入與輸出路徑都關進沙箱（擋掉指向沙箱外的符號連結）。同時是函式庫：`createRegistry(keys)` 由呼叫端傳金鑰，不讀 `process.env`。

**輸入圖 / 差異處理**：`inputImages` 是檔案路徑清單，三家各自處理：Google 當內容，OpenAI 改走 `images.edit`，Reve 當 `references`（最多 8 張），FLUX 不支援（丟「FLUX models do not support input images」）。送出前先檢查數量上限，再讀檔，避免先把一堆檔讀進記憶體。

**差異處理的好例子**：`background: "transparent"` 對不支援的模型會在送出前報錯，訊息：「`${model}` cannot return a transparent background. Only OpenAI gpt-image models produce an alpha channel; use background "auto" or "opaque" with `${model}`.」（原文）。理由寫在註解：供應商忽略這欄位會回傳看似正常的不透明圖，使用者付了錢才發現。

**錯誤**：直接丟 `Error`，訊息帶供應商名（如「Gemini request failed: …」）；Reve 的內容政策拒絕有專屬訊息。Gemini 若因 `thinking` 參數失敗，會去掉該參數重試一次（摘要）。

**結果回傳**：只回一段 JSON 文字：`model`、`savedFiles`（絕對路徑）、`settings`、`description`（選用）。沒有圖片內容區塊。

**可借鏡**：
- 工具只在能用時才註冊；模型列舉依已設定金鑰縮減。
- 不支援的組合在「送出前」失敗，並說明改用什麼。
- 先檢查張數上限再讀檔。
- 輸入輸出路徑沙箱。
- 文件寫出實測時間，提醒外層設逾時。

**要避免**：
- 沒有結果圖片預覽，agent 看不到圖。
- 慢操作沒有任何進度或取消（FLUX 輪詢 120 秒上限寫死）。
- 模型友善名稱寫死在程式，新增模型要改碼。

## 5. mmodal-mcp（PyPI，LiteLLM 架構）

來源只有 PyPI JSON 與 README（0.8.5，2025-11-07；依賴含 `mcp[cli]>=1.20.0`、`litellm>=1.48.6`、pillow、pydantic-settings、python-docx、python-pptx、openpyxl、pypdf）。PyPI 沒登記原始碼網址，GitHub 搜尋也找不到同名 repo，所以星數、最後 commit 與所有程式行為：未能確認。以下全是 README 的描述。

**工具**：`generate_image`、`describe_asset`（圖片、簡報、試算表、PDF 的描述）、`validate_asset`（比對描述）。

**設定風格**：環境變數，沿用 LiteLLM 的 `provider/model` 字串。`LITELLM_DEFAULT_MODEL` / `LITELLM_DEFAULT_API_KEY` / `LITELLM_DEFAULT_API_BASE` / `LITELLM_DEFAULT_EXTRA_PARAMS`（JSON，套用到所有呼叫）；用途別覆寫：`LITELLM_IMAGE_MODEL`、`LITELLM_DOCS_MODEL`、`LITELLM_TEXT_MODEL`，各自也有 `*_API_KEY` / `API_BASE` / `EXTRA_PARAMS`，沒設就回退到預設。範例中金鑰用 `${GEMINI_API_KEY}` 這種寫法。也就是說它跟我們一樣是「一個用途一個模型」，但沒有供應商與別名的分層，也沒有 TOML。

**編輯 / 遮罩**：README 沒有編輯或遮罩工具：未能確認。

**慢生成 / 逾時**：README 沒提：未能確認。有 `CACHE_TTL_SECONDS`、`FILE_RETENTION_DAYS` 之類的儲存設定。

**錯誤 / 結果格式（README）**：每個回應都是同一結構：`data`、`metadata`、`validation`、`assistant_hint`、`retry_suggestions`、`retry_history`、`final_guidance`。「Validation returns actionable checklists, so autonomous agents can retry with confidence.」（原文）。`generate_image` 可設 `validate_output` 與 `max_validation_retries`，讓伺服器用文字模型檢查生成圖是否符合 `acceptance_criteria`，不符就自動重試。回傳同時有 base64 與持久的 resource URI（「Dual Access」）。

**可借鏡**：
- 「生成後自動驗證並重試」與每個回應的 `assistant_hint` / `retry_suggestions`。
- 輸出尺寸有 `IMAGE_MIN_DIMENSION` / `IMAGE_MAX_DIMENSION` 範圍檢查。

**要避免（推論，沒讀程式）**：驗證重試會多花費模型呼叫，且 README 沒說成本上限；單一環境變數式設定在多模型時變得很長。

## 6. shinpr/mcp-image

**工具（摘要，`src/server/mcpServer.ts`）**：只有一個 `generate_image`；編輯是同一工具加 `inputImagePaths`。另附一個 Agent Skill（`skills/image-generation`，講提示詞寫法）。

**慢生成 / 逾時**：沒有工作 ID。Seedream 有 `SEEDREAM_IMAGE_TIMEOUT_MS = 300000`，用 `AbortSignal.timeout`，並與請求取消訊號合併（`AbortSignal.any`）；逾時回 `NetworkError('Timeout during Seedream image generation')`，`failureType: 'timeout'`。每個工具呼叫都接收 MCP 的 `AbortSignal` 並往下傳到 OpenAI / Gemini 呼叫，使用者取消時會真的中止。OpenAI、Gemini 沒有明確逾時常數：未能確認（SDK 預設）。README 提到「Higher settings can take longer and cost more」（品質預設 `fast` / `balanced` / `quality`），沒給秒數。

**模型 / 供應商選擇**：`IMAGE_PROVIDER`（`gemini` 預設 / `openai` / `seedream`）加每次呼叫的 `provider` 覆寫。品質只有三個抽象預設值，各供應商自己對應到實際模型與參數。供應商差異集中在 `imageProviderRegistry.ts`：每家有 `createImageClient`、`createTextClient`、`validateImageOptions`，送出前先驗證（例如 Seedream 不支援 4K、只收 PNG/JPEG；`useGoogleSearch` 只有 Gemini）。

**設定風格**：只有環境變數（`GEMINI_API_KEY`、`OPENAI_API_KEY`、`ARK_API_KEY`、`IMAGE_OUTPUT_DIR`、`IMAGE_QUALITY`、`SKIP_PROMPT_ENHANCEMENT`）。

**編輯 / 遮罩**：沒有遮罩參數；編輯就是把來源圖當輸入圖加提示詞。輸入圖限 PNG/JPEG/WebP、每張 10 MiB，需絕對路徑。

**提示詞增強**：預設用同一供應商的文字模型把短提示詞改寫成結構化提示詞，失敗時用原提示詞（程式：「A failed enhancement is not fatal: the original prompt is used instead.」原文），可用 `SKIP_PROMPT_ENHANCEMENT=true` 關閉。工具描述叫 agent「pass the user's intent as they gave it」，避免二次擴寫（摘要）。

**錯誤（有結構，可借鏡）**：回 `isError: true`，內容是 JSON `{error: {code, message, suggestion}}`。每個錯誤類別都有 `code` 與 `suggestion`，例如 `INPUT_VALIDATION_ERROR`、`FILE_OPERATION_ERROR`、`GEMINI_API_ERROR`、`IMAGE_API_ERROR`；建議文字依訊息關鍵字產生，如「Wait before retrying or upgrade API quota limits」（原文，429/quota）、「The image provider is temporarily unavailable. Please retry after a few moments」（原文，逾時/502/503）。原始上游細節放 `context`，經過清理（sanitize）才輸出，避免把金鑰或提示詞內容送回給 agent。

**結果回傳**：存檔後回一個 `type: 'resource'` 的 JSON 文字（內含 `file://` URI、名稱、MIME、`metadata`：model、provider、processingTime、contextMethod），README 稱「returned to the assistant as an MCP resource」。沒有嵌入圖片內容區塊（程式只組一個 text 區塊，內含 JSON）。

**可借鏡**：
- 抽象品質三檔（fast/balanced/quality）由供應商層對應。
- 錯誤固定三欄 `code / message / suggestion`，並清理上游細節。
- 取消訊號貫穿到供應商呼叫。
- 每個供應商送出前驗證選項。

**要避免**：
- 提示詞增強預設開啟，會多一次文字模型呼叫與改寫風險。
- 結果只回路徑，agent 看不到圖。
- 以錯誤訊息關鍵字猜建議，脆弱。

## 7. qhdrl12/mcp-server-gemini-image-generator

**工具（`server.py`）**：`generate_image_from_text`、`transform_image_from_encoded`（base64）、`transform_image_from_file`（路徑）。只有 Gemini，預設模型字串 `gemini-3-pro-image-preview`，每個工具都有 `model` 參數。

**慢生成 / 逾時**：沒有任何逾時、重試或進度。更糟的是在 `async` 函式裡直接呼叫同步的 `client.models.generate_content(...)`，會卡住事件迴圈，生成期間伺服器無法處理其他請求（從程式直接看到）。

**設定**：環境變數 `GEMINI_API_KEY`、`OUTPUT_IMAGE_PATH`。

**編輯 / 遮罩**：沒有遮罩；轉換就是把圖加提示詞送 Gemini。

**錯誤**：全部 `except Exception` 後 `return f"Error generating image: {e}"`，是一般字串，不是 `isError`；agent 會把錯誤當成「圖片路徑」。

**結果回傳**：只回存檔路徑字串。

**額外呼叫**：每次生成多呼叫兩次 Gemini：一次翻譯提示詞成英文（`translate_prompt`），一次用模型替圖片取檔名（`convert_prompt_to_filename`）。失敗時退回原提示詞或隨機檔名。

**要避免**：同步呼叫放進 async、錯誤用成功回傳值、為了取檔名多花一次模型呼叫、每次呼叫都重建 client。

## 8. 與我們設計的對照

我們的設計來自 `CLAUDE.md` 的描述（image 伺服器、LiteLLM、`gen_model` / `edit_model`、TOML 的供應商與別名、白色 = 編輯的遮罩慣例、Gemini 貼回、`stability_edit` 只在有金鑰時註冊）。

| 項目 | 我們 | lansespirit | image-gen-mcp-server（歷史版） | mcp-imagenate | mmodal-mcp | shinpr/mcp-image | qhdrl12 |
|---|---|---|---|---|---|---|---|
| 模型呼叫層 | LiteLLM | 各家原生 SDK | 各家 REST | 各家原生 SDK | LiteLLM（README） | 各家原生 SDK | Gemini SDK |
| 設定 | TOML 分層，供應商、別名、`<purpose>_model` | 環境變數 `A__B__C` | 環境變數 | 環境變數 | 環境變數，用途別覆寫 | 環境變數 | 環境變數 |
| 選模型 | `model` 參數或 purpose 預設，無內建預設 | `model` + 全域預設 | `provider=auto` 依提示詞關鍵字 | 列舉（依金鑰縮減） | 預設 + 用途別 | `provider` + 三檔品質 | `model` 字串 |
| 慢生成 | 單次呼叫等待（我們的做法，細節以專案為準） | 逾時設定（30 / 300 秒） | 30 / 60 / 90 秒逾時、重試、後備 | FLUX 輪詢 120 秒、Reve 300 秒；文件寫出實測時間 | 未能確認 | Seedream 300 秒、取消訊號傳遞 | 無（且阻塞事件迴圈） |
| 工作 ID / 輪詢 / 進度 | 無 | 無（`task_id` 只是識別碼） | 無 | 無 | 未能確認 | 無 | 無 |
| 編輯遮罩 | 白 = 編輯，依供應商轉換；Gemini 貼回 | 只 OpenAI；Gemini 直接報錯 | OpenAI 傳 mask；Gemini 當第二張圖；BFL 換 Fill 模型 | 無遮罩 | 無編輯 | 無遮罩 | 無遮罩 |
| 不支援時 | 依能力表（LiteLLM） | 執行時才報錯 | 執行時報錯並列出可用供應商 | 送出前報錯並說明改用什麼 | 未能確認 | 送出前驗證 | 不適用 |
| 錯誤 | LiteLLM 例外轉 `ToolError` 子類 | 例外 + `error_code` | `isError` JSON `{error, tool}` | 丟 `Error`，帶供應商名 | `retry_suggestions` | `isError` JSON `{code, message, suggestion}`，清理上游細節 | 一般字串（錯誤混在成功值） |
| 結果 | 存檔 + `[text, Image, ...]`（路徑與小預覽） | URL + resource URI | base64（大圖存檔） / 路徑 | 只有 JSON 路徑 | base64 + resource URI | JSON 路徑（resource 形式） | 路徑字串 |
| 工具註冊 | `stability_edit` 只在有金鑰時註冊 | 全註冊 | 全註冊 | 影片只在有金鑰時註冊；模型列舉依金鑰縮減 | 未能確認 | 單工具 | 固定 |
| 輸入圖 | 路徑或 URL，暫存下載 | 僅 base64 | data URL / 路徑 / `file://` | 路徑（有沙箱） | 路徑 / ID | 絕對路徑，10 MiB | base64 或路徑 |

我們目前相對強的地方：能力用 LiteLLM 表推導而不是手寫；遮罩有統一慣例並對 Gemini 貼回保證遮罩外不變；回傳含預覽圖；設定有供應商與別名分層。這些在 6 個專案裡都沒看到同等實作。

## 9. 值得採用的想法（依優先順序）

1. **不支援的組合在送出前失敗，並寫明改用什麼（mcp-imagenate、shinpr）。** 例如透明背景、輸入圖數量上限、某模型不能用遮罩：用 LiteLLM 能力表在呼叫前攔下，訊息說出「哪個模型不行、哪些可以」。原因：供應商常默默忽略欄位，回傳看似正常的圖，付了費才發現。我們已有 `PurposeNotConfiguredError` 與 `ContextTooLongError` 這種寫明下一步的風格，延伸到更多參數即可。
2. **錯誤固定結構 `code / message / suggestion`，上游細節先清理再給 agent（shinpr）。** 我們已把例外轉成 `ToolError` 子類，可以替每個子類加固定的建議句（429 要等多久、逾時可以降低尺寸或換快模型、驗證失敗改哪個欄位）。同時確認不把金鑰、完整上游回應帶回。
3. **逾時要有一個明確、可設定的值，並在文件寫出各供應商實測時間（mcp-imagenate；反例 image-gen-mcp-server 的 30 秒預設與 qhdrl12 的阻塞）。** 檢查我們的 LiteLLM 呼叫是否有 `timeout`，給慢模型（高畫質、4K、Reve 這類 40-80 秒）合理預設，並在供應商設定上允許覆寫；訊息寫「X 秒內沒有回應」而不是泛稱錯誤。需要時再評估取消訊號是否傳到 LiteLLM 呼叫（shinpr 做了，我們這次沒查我們的程式，不下結論）。
4. **生成與編輯都不要靜默改用別的供應商；若要後備，必須明說並檢查能力（反例：image-gen-mcp-server 的 fallback）。** 我們目前沒有後備機制，維持這樣即可；若將來加，要在結果文字寫明換了哪個模型，且編輯路徑要確認後備有遮罩能力。
5. **模型能力清單回傳給 agent（lansespirit 的 `list_available_models`、mcp-imagenate 的列舉隨金鑰縮減）。** 我們已有 `list_models`；可考慮讓它也回報每個模型支援哪些功能（遮罩、透明背景、輸入圖上限），讓 agent 在呼叫前就知道，與第 1 點互補。

不建議採用：提示詞自動增強（shinpr）與生成後自動驗證重試（mmodal-mcp）會多出模型呼叫與費用，也會改寫使用者意圖；若要做，必須預設關閉並有成本上限。

## 10. 這次研究的限制

- mmodal-mcp 沒讀程式碼（PyPI 沒登記原始碼網址，GitHub 找不到同名 repo；沒下載 wheel），所以它的逾時、錯誤、編輯行為都是「未能確認」。
- merlinrabens 專案讀的是 2025-09-30 的歷史版；它之後已改名、轉型，現況不是 MCP 伺服器。
- 沒有實際執行任何專案，所有「行為」都是從原始碼與 README 讀出；README 與程式不一致處（lansespirit 的 base64、編輯支援範圍）已標明。
- 星數與日期取自 2026-12-02 的 GitHub API / PyPI JSON。
- mcp-imagenate、shinpr README 提到的模型名稱（如 `gpt-image-2.6-flare`）沒有對照供應商官方文件核實，不要當事實引用。
