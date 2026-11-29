# 07: Gemini 的 9.5 小時長度上限偏高，9.4 小時的錄音被拒絕

**Status:** resolved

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

## 決定（2026-11-29）

比照 video-manual-findings 02：**長度由供應商判斷，工具不再為 Gemini 設時間上限。** 極限隨模型與內容而變，固定的數字對某些模型一定是錯的。

### 要做的事

1. **audio 的 Gemini 不設 `max_seconds`**（`audio/limits.py`）；欄位與 `prepare()` 的檢查保留，給之後真的有固定上限的 vendor 用。
2. 供應商說「太長」時附兩個做法：已在 `listen_audio` 實作（當天稍早），這次實測確認有效。
3. README、CLAUDE.md 的說法改為「不設上限」。
4. 檢查表：#33 改為「供應商說錄音太長」（9.6 小時，供應商拒絕，不計費）；#37 改為「接近極限的錄音收得下」（約 8.6 小時，要花錢）。

### 驗收

- 測試：Gemini 的錄音不因長度在呼叫前被拒絕；固定上限的 vendor 仍在呼叫前拒絕（既有測試）。
- 實測：改寫後的 #33、#37 通過，記錄在新的實測紀錄。

## 結果（2026-11-29）

已實作上述 1 到 4，測試與 ruff 通過。實測：audio#33（9.6 小時被供應商拒絕，訊息含原文與兩個做法）、audio#37（8.6 小時成功），見 [audio-2026-11-29-2.md](../../../docs/manual-testing/runs/audio-2026-11-29-2.md)。ADR 0005 與 `.scratch/audio/spec.md` 仍寫 9.5 小時（當時的決定），原文沒有改動，但都已加上一段指向現況的更新說明。
