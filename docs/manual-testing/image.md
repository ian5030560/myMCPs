# 圖片伺服器實測清單

`mymcps-image` 的 mock 測試無法證明它能和真實供應商一起運作，這份清單列出需要手動驗證的檢查。操作方式見 [README.md](README.md)；撰寫規則見 [docs/agents/manual-testing.md](../agents/manual-testing.md)。

項目的結果不寫在這裡，每次執行另外記錄在 `runs/`。引用項目時寫 `image#N` 並附簡短描述。

## 設定檔範本

最小設定（Gemini）：

```toml
output_dir = "C:/path/to/mymcps-out"

[image]
gen_model  = "gemini/gemini-3.1-flash-image"
edit_model = "gemini/gemini-3.1-flash-image"
```

測 Stability 時，呼叫時傳 `model="stability/sd3.5-large"`，不必改設定檔。

測試素材：[assets/photo.png](assets/photo.png)（512×512）和 [assets/mask.png](assets/mask.png)（同尺寸，左半白＝改，右半黑＝留）。工具的路徑參數請給它們的絕對路徑。

## 清單

### 啟動與 `list_models`

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #1 | 啟動 | 用範本設定檔啟動伺服器，看 stderr 與 stdout | stderr 列出載入的檔案；stdout 沒有雜訊；不出現 Traceback | 無 |
| #2 | 沒有 Stability 金鑰時的工具清單 | `tools/list` | 只有 `list_models`、`generate_image`、`edit_image`、`check_generation_status` | 無 |
| #3 | `list_models` | 呼叫 `list_models` | 兩個用途顯示設定的模型；沒有金鑰或端點 | 無 |
| #4 | 設定檔有誤 | 把區段寫成 `[imgae]` 後啟動 | 啟動失敗，stderr 指出檔案、區段與欄位，客戶端看到「Connection closed」 | 無 |
| #5 | 用途設到不支援的模型 | 把 `gen_model` 設成 `gpt-4o` 後啟動 | 啟動後數秒內 stderr 出現警告（在握手之後，ADR 0008），伺服器照常啟動 | 無 |
| #6 | 別名缺金鑰時的 `key_configured` | 設一個別名，不提供它的金鑰，呼叫 `list_models` | 該別名的 `key_configured` 為 false | 無 |

### 所有工具共用

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #7 | `output_dir` 不合法時在呼叫前被拒絕 | 對 `generate_image`、`edit_image` 傳 `output_dir="/tmp/x"` 與 `"../x"`，不設任何金鑰 | 被拒絕，訊息說明 `output_dir` 的問題，而不是缺金鑰；**而且不應已經花錢** | 無 |

### `generate_image`

`generate_image` 與 `edit_image` 是背景工作：呼叫立刻回傳工作編號，圖片要用 `check_generation_status` 取得（見下方「背景工作」）。下表中「回傳路徑與預覽」指的是**完成後的查詢結果**。

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #8 | 用途沒設定模型 | 設定檔不寫 `gen_model`，呼叫 `generate_image` | 錯誤訊息指出 `gen_model` 與 `[image]` 區段 | 無 |
| #9 | 沒有金鑰 | 不設任何金鑰，呼叫 `generate_image` | 可讀的一行錯誤，指出要在設定檔的 `[providers.<廠商>]` 寫 `api_key`，或設哪個環境變數，沒有 Traceback | 無 |
| #10 | Gemini，只給 prompt | `prompt=cat` | 回傳路徑與預覽，檔案可開啟 | `GEMINI_API_KEY`、會計費 |
| #11 | Stability 一次多張 | `model="stability/sd3.5-large"`，`n=3` | 三次獨立呼叫、三個不同檔名 | `STABILITY_API_KEY`、會計費 |
| #12 | 輸出子資料夾 | `output_dir="logos"` | 存到輸出資料夾的 `logos` 子資料夾 | `GEMINI_API_KEY`、會計費 |
| #13 | OpenAI 的 `n`、`size`、`quality` | `n=2`，加上 `size`、`quality` | 一次呼叫出兩張；尺寸符合 | `OPENAI_API_KEY`、會計費 |

### `edit_image`

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #14 | 圖片路徑不存在 | `image` 給不存在的路徑 | `File not found: ...` | 無 |
| #15 | Stability 模型、沒有遮罩 | `model="stability/..."`，不給 `mask` | 說明需要遮罩，並建議改用其他模型或 `stability_edit` | 無 |
| #16 | Stability 模型、給參考圖 | `model="stability/..."`，給 `references` | 說明 Stability 一次只編輯一張圖 | 無 |
| #17 | Gemini 無遮罩 | 給圖片與 prompt | 成功 | `GEMINI_API_KEY`、會計費 |
| #18 | **Gemini 有遮罩** | `photo.png`、`mask.png` 與 prompt | 遮罩外的像素與原圖**逐像素相同**；遮罩內有變化；邊界沒有位移 | `GEMINI_API_KEY`、會計費 |
| #19 | Stability 有遮罩 | `model="stability/..."`，`photo.png` 與 `mask.png` | 走 inpaint，成功 | `STABILITY_API_KEY`、會計費 |
| #20 | 遮罩尺寸與原圖不同 | 給尺寸不同的遮罩 | 正確縮放，或給清楚的錯誤 | `GEMINI_API_KEY`、會計費 |
| #21 | 圖片用 http(s) URL | `image` 給圖片網址 | 成功，暫存檔被清掉 | `GEMINI_API_KEY`、會計費 |
| #22 | 非圖片檔當 `image` | `image` 給文字檔 | 可讀的錯誤，不是 Traceback | 無 |
| #23 | **OpenAI 有遮罩（白 = 改）** | `model="openai/..."`，`photo.png` 與 `mask.png` | 只有白色那半改變；轉成「透明 = 改」的方向正確 | `OPENAI_API_KEY`、會計費 |
| #24 | OpenAI 無遮罩、給參考圖 | `model="openai/..."`，給 `references` | 成功 | `OPENAI_API_KEY`、會計費 |

### `stability_edit`

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #25 | 沒有金鑰時看工具清單 | 不設 Stability 金鑰，`tools/list` | 沒有 `stability_edit` | 無 |
| #26 | 有金鑰時看工具清單 | 設 `STABILITY_API_KEY` 或 `[providers.stability] api_key`，`tools/list` | 工具出現 | `STABILITY_API_KEY` |
| #27 | `remove_background` | `operation=remove_background` | 成功 | `STABILITY_API_KEY`、會計費 |
| #28 | `erase`，帶遮罩 | `operation=erase`，`photo.png` 與 `mask.png`，`grow_mask=3` | 遮罩區被清掉 | `STABILITY_API_KEY`、會計費 |
| #29 | `outpaint` 只給一個方向 | `operation=outpaint`，只給 `left=200` | 只向左擴 | `STABILITY_API_KEY`、會計費 |
| #30 | `search_and_replace` 缺參數 | 不給 `search_prompt` | 不呼叫 API，直接說明缺什麼 | 無 |
| #31 | `search_and_recolor` | `operation=search_and_recolor`，給 `prompt` 與 `select_prompt` | 成功 | `STABILITY_API_KEY`、會計費 |
| #32 | 放大 | `upscale_fast`、`upscale_conservative` | 成功，解析度提高 | `STABILITY_API_KEY`、會計費 |
| #33 | Stability 走代理端點 | `[providers.stability]` 指向代理端點 | 請求確實走代理 | `STABILITY_API_KEY`、會計費 |

### 背景工作（`check_generation_status`）

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #37 | 呼叫立刻回傳 | Gemini 模型，`generate_image` 的 `prompt=cat`，計時 | 一兩秒內回傳含工作編號的說明文字，不是圖片 | `GEMINI_API_KEY`、會計費 |
| #38 | 輪詢到完成 | 依說明每 20 秒左右呼叫 `check_generation_status` | 先 `running`（含秒數），完成後回傳路徑與預覽；檔案可開啟 | `GEMINI_API_KEY`、會計費 |
| #39 | 在 Claude Desktop 聊天分頁走完整流程 | 請 Claude 產一張慢圖（不要用遠端裝置） | Claude 照說明輪詢、不重送，最後在對話裡看到圖 | `GEMINI_API_KEY`、會計費 |
| #40 | 同樣的請求不重複計費 | 圖還在生成時，再用完全相同的參數呼叫 `generate_image` | 回傳同一個工作編號，說明沒有送出新請求；供應商帳單只有一張圖 | `GEMINI_API_KEY`、會計費 |
| #41 | 伺服器重啟後查詢 | 圖還在生成時關閉並重開伺服器，再查舊編號 | 回覆 `interrupted`，指出輸出資料夾；重啟前已完成的編號仍可取得圖片 | `GEMINI_API_KEY`、會計費 |
| #42 | 輸出資料夾裡的紀錄 | 看輸出資料夾 | 有隱藏的 `.jobs` 資料夾，每個工作一個小 JSON，只有編號、請求雜湊、時間、檔案路徑與（失敗時）供應商的錯誤文字，沒有金鑰；完成超過 24 小時的紀錄被清掉 | 無 |
| #43 | 明確的逾時與不重試被真實 LiteLLM 接受 | 對 Gemini、OpenAI、Stability 各出一張圖（或 `edit_image`） | 不出現「unexpected keyword」或參數錯誤；Stability 路徑也成功 | `GEMINI_API_KEY`、`OPENAI_API_KEY`、`STABILITY_API_KEY`、會計費 |
| #44 | 未知編號 | `check_generation_status` 給 `job_id="000000000000"` | 說明沒有這個工作，並指出輸出資料夾；不是錯誤堆疊 | 無 |

### Provider 與金鑰路由

#34 與 #35 不需要真的 OpenAI 金鑰：起一個假的本機 HTTP 服務，只印出請求標頭，用假金鑰測路由即可。

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #34 | 自架端點：provider 加別名連結 | provider 設 `api_base` 指向假服務，別名用 `provider` 連結它 | 請求送到該端點，帶 provider 的金鑰 | 無 |
| #35 | 官方金鑰不會送到自架端點 | 同時設 `OPENAI_API_KEY`，呼叫時傳 raw 字串 `openai/...` | 仍走官方端點，**自架端點收不到 OpenAI 金鑰** | 無 |
| #36 | provider 與別名的 `extra` 衝突 | 兩邊設同一個 `extra` 欄位、不同的值 | 別名的值生效 | 無 |

### MCP Bundle（Claude Desktop）

這一節檢查用 `python bundle/build.py` 打包出的 `.mcpb`，必須在真的 Claude Desktop 上做。每次測試要寫明 Desktop 版本與安裝方式（Microsoft Store 版或一般版）。

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #45 | 安裝 | 在 Claude Desktop 開啟 `.mcpb`（或「設定 → 擴充功能」安裝） | 安裝成功，沒有錯誤；表單只有一個欄位：設定檔；沒有任何金鑰欄位 | 需要 Claude Desktop 與建置出的 `.mcpb` |
| #46 | 安裝耗時 | 用碼表，從按下安裝到畫面顯示完成 | 記下秒數（原型只有檔案時間戳估計約 80 秒）；與 #47 分開記錄 | 需要 Claude Desktop 與建置出的 `.mcpb` |
| #47 | 第一次啟動耗時 | 安裝後第一次啟動：用碼表量從啟動到 `list_models` 等工具出現；冷的狀態要先刪掉擴充功能資料夾裡的快取 | 記下秒數；超過 60 秒時記下用戶端是否取消啟動、重啟一次後能否恢復；與 #46 分開記錄 | 需要 Claude Desktop 與建置出的 `.mcpb` |
| #48 | 實際執行的 uv 指令 | 安裝後看工作管理員或程序命令列，以及擴充功能資料夾 | 指令含 `run --frozen --python 3.10 --extra image --directory <擴充功能資料夾>` 與 `python -m mymcps.image.server`；記下 Desktop 用的 uv 版本 | 需要 Claude Desktop 與建置出的 `.mcpb` |
| #49 | 已安裝的 `litellm` 版本 | 在擴充功能資料夾的環境裡查 `litellm` 的版本 | 等於 `requirements.txt` 固定的版本（ADR 0003） | 需要 Claude Desktop 與建置出的 `.mcpb` |
| #50 | 金鑰寫在設定檔 | 只在 `[providers.gemini]` 直接寫 `api_key`；再加上 `[providers.stability]` 的 `api_key`，各啟動一次 | 只有 Gemini 時，`list_models` 顯示其他金鑰缺少、沒有 `stability_edit` 工具；加了 Stability 後工具出現；輸出不含金鑰 | 需要 Claude Desktop 與建置出的 `.mcpb`、設定檔裡的 Gemini 金鑰 |
| #51 | 設定檔欄位 | 留空，再改選一個設定檔，各啟動一次 | 留空時讀 `~/.mymcps/config.toml`；選了檔案時讀該檔 | 需要 Claude Desktop 與建置出的 `.mcpb` |
| #52 | `list_models` | 在對話中要求列出模型 | 列出 `config.toml` 設定的模型，輸出不含金鑰 | 需要 Claude Desktop 與建置出的 `.mcpb` |
| #53 | 本機聊天分頁產圖 | 在本機聊天分頁要求產一張圖 | 取得工作編號、查詢後在對話裡看到圖，沒有重送請求 | 需要 Claude Desktop 與建置出的 `.mcpb`、`GEMINI_API_KEY`、會計費 |
| #54 | 慢圖（超過 60 秒） | 用較慢的請求（例如較大張或較複雜）產圖，多次直到出現超過 60 秒的一次 | 記下客戶端是否中斷、Claude 是否用工作編號等到完成、有沒有重送 | 需要 Claude Desktop 與建置出的 `.mcpb`、`GEMINI_API_KEY`、會計費 |
| #55 | 重啟後查詢進行中的工作 | 圖還在生成時關掉 Claude Desktop（或停用再啟用擴充功能），重開後查舊編號 | 回覆 `interrupted` 並指出輸出資料夾；重啟前已完成的編號仍可取得圖片 | 需要 Claude Desktop 與建置出的 `.mcpb`、`GEMINI_API_KEY`、會計費 |
| #56 | 沒有網路時安裝 | 斷網安裝（先清掉快取），再恢復網路重試 | 錯誤訊息看得懂，不是靜默失敗；恢復網路後可以重試成功 | 需要 Claude Desktop 與建置出的 `.mcpb` |
| #57 | 升級覆蓋安裝 | 安裝新版 `.mcpb` 蓋過舊版 | 設定檔欄位的值保留，不需要重選；設定檔裡的金鑰不受影響 | 需要 Claude Desktop 與建置出的 `.mcpb` |

## 建議的執行順序

1. Gemini 金鑰：#5、#6 → #10 → #17 → **#18**。
2. Stability 金鑰：#11 → #19 → #25～#33。
3. 假的本機服務驗證 #34、#35。
4. 取得 OpenAI 金鑰後補 #13、#23、#24。
5. 背景工作：#44 → #37 → #38 → #40 → #41 → #42；#39 在 Claude Desktop 聊天分頁做；#43 在三家各出一張。
6. MCP Bundle（在 Claude Desktop）：#45 → #46 → #47 → #48 → #49 → #50～#52 → #53；#54～#57 視情況。

不需要金鑰的項目（需求為「無」）隨時可以跑，不會花錢。

## 這份清單不能證明的事

- 各供應商的模型名稱與帳號權限（只能看到實際回應）。
- `size`、`quality`、`n` 被 LiteLLM 忽略或改寫的方式，要以實際出圖為準。
- macOS 行為（bundle 也一樣：沒有 macOS 機器實測；Windows ARM64 同）。
