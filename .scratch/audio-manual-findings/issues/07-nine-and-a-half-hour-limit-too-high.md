# 07: Gemini 的 9.5 小時長度上限偏高，9.4 小時的錄音被拒絕

**Status:** needs-triage

**Found by:** audio#37（9.4 小時的錄音是否收得下），2026-11-29 實測。

## 觀察

`long-silence-94.mp3`（16 kHz 單聲道靜音，33,840 秒 = 9.4 小時，33.8 MB），模型 `gemini/gemini-3.8-flash`，呼叫 `listen_audio`。

工具的長度檢查通過（`audio/limits.py` 的 `max_seconds` 是 9.5 小時），壓縮後經 Files API 上傳，供應商拒絕：

```
litellm.ContextWindowExceededError: ... GeminiException - {"error": {"code": 400,
"message": "The input token count exceeds the maximum number of tokens allowed (1048576);
input token count: 1110766.", "status": "INVALID_ARGUMENT"}}
```

整個呼叫約 92 秒。供應商端事後的檔案列表是空的（`{}`），上傳的檔案已被刪除。

## 數字

- 33,840 秒對應 1,110,766 個輸入 token，每秒約 32.8 個。
- 上限 1,048,576 個 token，所以這個模型、這份內容的極限約在 31,950 秒（約 8.9 小時）。
- 每秒 32.8 個與檢查表的估算（每秒 32 個）吻合；Gemini 3 文件寫的是每秒 25 個，這次實測比文件高。
- 工具目前的 9.5 小時（34,200 秒）比實際極限高；在約 8.9 到 9.5 小時之間的錄音，會通過檢查、上傳、被供應商拒絕。

## 影響

- 與 video-manual-findings 02 同類：長度上限寫死，但每秒 token 數隨模型與內容而變。
- 這次錯誤訊息保留供應商原文，並接上 `start`／`end` 與先轉錄兩個做法（listen_audio 的過長處理，當天稍早加入），所以使用者看得到下一步。

## 沒有確認的部分

- 其他模型的每秒 token 數。
- 有聲音內容的錄音的每秒 token 數（這次是靜音）。
