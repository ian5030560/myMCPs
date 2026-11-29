# 02: Gemini 的 3 小時長度上限偏高，2.9 小時的影片被拒絕

**Status:** resolved

**Found by:** video#28（約 3 小時的影片真的收得下），2026-11-28 實測。

## 觀察

`long3h.mp4`（1 fps 的純黑畫面、8 kHz 單聲道靜音，約 3.05 小時，1.1 MB），模型 `gemini/gemini-3.8-flash`。

`end=10440`（2.9 小時）送出，工具的長度檢查通過（`limits.py` 的 `max_seconds` 是 3 小時），供應商拒絕：

```
litellm.ContextWindowExceededError: ... GeminiException - {"error": {"code": 400,
"message": "The input token count exceeds the maximum number of tokens allowed (1048576);
input token count: 1073998.", "status": "INVALID_ARGUMENT"}}
```

用同一支影片再試 `end=10100`（約 2.81 小時）成功，答案是 "The screen is completely black."。

## 數字

- 10440 秒對應 1,073,998 個輸入 token，每秒約 103 個 token。
- 上限 1,048,576 個 token，所以這個模型、這份內容的極限約在 10,190 秒（約 2.83 小時）。
- 工具目前的 3 小時（10,800 秒）比實際極限高，在 2.83 到 3 小時之間的影片，會通過檢查、傳完、計費後才被供應商拒絕。

## 影響

- 供應商的錯誤訊息是 `ContextWindowExceededError`，沒有建議 `start`／`end` 或 `extract_frames`，與工具對超過上限的一貫做法不同。
- 每秒的 token 數取決於模型與影片內容。這支影片又小又靜，音訊是靜音，所以每秒 103 個可能是接近下限的數字；有畫面變化的影片可能更高，極限會更短。這次沒有量。
- 檢查表 #28 寫的是「若供應商拒絕，把 `limits.py` 的 `max_seconds` 改成實測值」，但實測值會隨模型與內容而變。

## 沒有確認的部分

- 其他模型（`gemini-2.5-pro` 等）的每秒 token 數。
- 畫面有變化、有聲音的長影片的每秒 token 數。

## 補充資料（2026-11-28）

- 每秒的 token 數因模型世代而異：Gemini 3 影片每影格約 70 個、音訊每秒約 25 個；較舊的模型影片每秒約 263 個、音訊每秒 32 個。Google 的影片理解頁面給的概略長度，是預設解析度下有音訊約 45 分鐘、沒有音訊約 1 小時。所以 3 小時只在 Gemini 3 低解析度時接近成立。
- 上限本身也因模型而異（論壇上有 32,768、65,536、131,072 的回報；audio 的轉錄模型是 98,304）。
- LiteLLM 1.104.0 沒辦法在送出前量 Gemini 影片的 token：`litellm.acount_tokens` 對 `clip.mp4` 回 97（`local_tokenizer`），真實用量 2646。原因是它呼叫 Gemini 計數器時傳 `contents=None`，計數器不看 `messages`，失敗後悄悄退回本機估算；LiteLLM 內部的 Gemini 計數器另外需要沒有安裝的 `google-genai`。直接打 Gemini 的 `countTokens` REST 得到 3074（每秒約 102.5 個），與被拒絕時回報的比率（每秒約 102.9 個）一致。
- 本機重新編碼的成本：1080p 的一般畫面每秒影片約 0.11 秒，720p 雜訊約 0.25 秒。一支 3 小時的 1080p 影片要重新編碼約 20 分鐘、上傳約 750 MB，才會知道供應商收不收。
- 供應商回 400 的請求不計 token 費，但算進配額（非官方的 FAQ 鏡像與論壇；沒有找到官方第一手頁面）。

## 決定（2026-11-28）

**長度由供應商判斷，工具不再自己設時間上限。** 固定的上限不可能準（隨模型、解析度、內容而變），而且只擋得到超過 3 小時的影片；對舊模型而言，45 分鐘到 3 小時的影片它本來就擋不到。

### 要做的事

1. **video 的 Gemini 不設 `max_seconds`**（`video/limits.py`），長度變成未知，什麼都不因長度拒絕。`VendorLimits.max_seconds` 這個欄位與 `prepared()` 的檢查保留，給之後真的有固定上限的 vendor 用。
2. **供應商說「太長」時附上兩個做法**：LiteLLM 把它分類成 `ContextWindowExceededError`。`watch_video` 遇到時，保留供應商的原文，後面加一句兩個做法（用 `start`／`end` 分段，把目前的筆記帶進下一次的 `prompt`；或用 `extract_frames` 自己看幀）。這個分類要在 `LLMClient` 翻譯錯誤時保留下來（目前它被當成一般的供應商錯誤），讓 video 能辨認。
3. **不做送出前的 `count_tokens`**：LiteLLM 量不準；要準只能繞過 LiteLLM 直接打 Gemini REST，會多出一段只屬於 Gemini 的程式、自己處理金鑰與 Files API 的檔案網址。需要時另開票。
4. **README**：說明很長的影片會先在本機重新編碼、上傳，才知道放不放得下，建議先用 `start`／`end` 試一段。
5. **檢查表**：改寫 video#27 與 #28，改成「超過供應商上限時，錯誤含供應商原文與兩個做法」；video.md 的 `long3h.mp4` 說明一併更新。

### 驗收

- 測試：Gemini 的影片不因長度在呼叫前被拒絕；供應商回 `ContextWindowExceededError` 時，錯誤保留原文並含 `start`／`end` 與 `extract_frames`；其他供應商錯誤不受影響。
- 實測：改寫後的 video#27／#28 通過，記錄在新的實測紀錄。

### 後續（這次不做）

- audio 的 `listen_audio` 用同樣的固定上限（Gemini 9.5 小時）。照每秒 32 個 token 算約 109 萬個 token，也超過 1,048,576，但沒有實測。這次只在 audio 檢查表新增一項實測（約 9.4 小時的錄音交給 `listen_audio` 是否收得下），確認後再決定要不要比照 video。`transcribe_audio` 的分段要靠時間上限決定切點，不在此列。

## 結果（2026-11-28）

已實作：Gemini 不再設 `max_seconds`；`LLMClient` 把 `ContextWindowExceededError` 分類成 `ContextTooLongError`；`watch_video` 在供應商的原文後面附兩個做法（`TOO_LONG_ADVICE`，與固定上限的 vendor 共用）。實測：video#27（整支 3.05 小時被供應商拒絕，訊息含原文與兩個做法）、video#28（`end=10100` 成功），見 [video-2026-11-28-2.md](../../../docs/manual-testing/runs/video-2026-11-28-2.md)。

audio 的 9.5 小時上限當時尚未實測：audio#37 已加進檢查表，這次沒有跑。後續（2026-11-29）：實測被拒絕，見 [audio-manual-findings 07](../../audio-manual-findings/issues/07-nine-and-a-half-hour-limit-too-high.md)，已比照這張票處理。
