# 01: Gemini 有時不加括號寫時間，`timestamps=true` 就整個失敗

**Status:** needs-triage

**Found by:** video#21（時間標記），2026-11-28 實測。

## 觀察

`clip.mp4`（30 秒，每 5 秒換一個顏色），`watch_video` 的 `timestamps=true`，`prompt="When does each colour start?"`，模型 `gemini/gemini-3.8-flash`。工具在 prompt 後面附上要求「把時間寫成 `[hh:mm:ss]`」。

同一個請求重複執行，大部分次數成功，偶爾失敗：

- 經由工具執行 7 次：2 次回錯誤 `gemini/gemini-3.8-flash gave no timestamps in its answer. Call again without `timestamps`, or ask for the moments in the `prompt`.`，5 次成功。
- 直接用 LiteLLM 送出同樣的訊息 11 次（3 次加 8 次）：至少 2 次寫成 `[00:05]`（有括號、沒有小時，只有第一批 3 次有逐次記錄），工具認得；1 次完全沒有括號，原始回答如下，工具認不出任何時間：

```
Each colour starts at the following timestamps:

- **Red:** 00:00
- **Green:** 00:05
- **Blue:** 00:10
- **Yellow:** 00:15
- **White:** 00:20
- **Black:** 00:25
```

這些時間都是對的，只是少了括號。結果是供應商已經計費、答案本身正確，工具卻回傳錯誤，把答案丟掉。

## 影響

- `timestamps=true` 在 Gemini 上不穩定，無法依賴。
- 錯誤訊息建議「不帶 `timestamps` 再呼叫一次」，代表要再付一次錢。
- 不用括號的答案裡，沒有辦法把時間換算回原影片（`start` 不是 0 時會差一個 `start`）。

## 沒有確認的部分

- 其他有 `video_input` 能力的模型（例如 `gemini-2.5-pro`）是否也會漏括號。
- 括號缺失的機率是否與影片長度、`prompt` 內容有關；這次只試了 30 秒的短片與兩種 prompt。
