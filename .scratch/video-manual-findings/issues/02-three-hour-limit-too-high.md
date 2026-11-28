# 02: Gemini 的 3 小時長度上限偏高，2.9 小時的影片被拒絕

**Status:** needs-triage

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
