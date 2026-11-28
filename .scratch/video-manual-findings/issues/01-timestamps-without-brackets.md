# 01: Gemini 有時不加括號寫時間，`timestamps=true` 就整個失敗

**Status:** resolved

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

## 決定（2026-11-28）

### 實測：提示詞的措辭決定了漏括號的機率

`gemini/gemini-3.8-flash`，每種提示詞各 38 次（`clip.mp4` 兩種問題各 10 次，加上剪成 20 秒的影片三種問題各 6 次）：

| 提示詞 | 完整 `[hh:mm:ss]` | 只有 `[mm:ss]` | 完全沒括號 |
|---|---|---|---|
| 現行（附在問題後面的一句） | 2 | 29 | 7 |
| 下方的嚴格版，附在問題後面 | 38 | 0 | 0 |
| 嚴格版，放在問題前面 | 38 | 0 | 0 |

只測了一個模型和短片，所以提示詞只能降低機率，不能當作保證。

### 要做的事

1. **提示詞**：`watch_video` 與 `listen_audio` 在 `timestamps=true` 時附在問題後面的句子，改成下面的嚴格版（`listen_audio` 把 "video" 換成 "recording"）：

   ```
   When you mention a moment in the video, write it inside square brackets as [hh:mm:ss],
   for example [00:01:23], counted from the start of this video. Always use the square
   brackets and all three parts, even for a short video; never write a bare time such as
   00:05 or 0:05.
   ```

2. **找不到標記時不丟答案**（video 與 audio 共用的行為）：不再回 `gave no timestamps` 錯誤。
   - `start` 為 0（或沒給）：答案照原樣回傳，不加說明。
   - `start` 不為 0：答案照原樣回傳，最後加一行說明時間沒有換算、要加多少，例如
     `Note: the model wrote no [hh:mm:ss] marks, so the times in this answer were not moved by `start`; add 10 s (00:00:10) to any time it mentions.`；
     同時在 stderr 記一行警告。
   - 不放寬解析去改寫沒括號的時間：會誤改「下午 10:30」之類不相干的數字。
   - 不自動重問：要再付一次錢，也不保證成功。

3. **檢查表**：
   - 改寫 video#21：同一個請求跑 10 次，10 次都要有 `[hh:mm:ss]`、沒有錯誤。
   - audio 新增一項：`listen_audio` 的 `timestamps` 同一個請求跑 10 次，同樣的預期。

### 驗收

- 測試：嚴格版提示詞被送出（video 與 audio）；答案沒有標記時回傳答案而不是錯誤；`start` 不為 0 時有說明且說明的秒數正確；`start` 為 0 時沒有說明。
- 實測：video#21 與新增的 audio 項目通過，記錄在新的實測紀錄。

## 結果（2026-11-28）

已實作：`core/timing.py` 的 `cite_request`（嚴格版提示詞）與 `move_cited_times`（找不到標記時回傳答案，`start` 不為 0 時附說明並記警告），`watch_video` 與 `listen_audio` 共用。實測：video#21 與 audio#36 各 10 次，全部有完整的 `[hh:mm:ss]`，見 [video-2026-11-28-2.md](../../../docs/manual-testing/runs/video-2026-11-28-2.md) 與 [audio-2026-11-28.md](../../../docs/manual-testing/runs/audio-2026-11-28.md)。
