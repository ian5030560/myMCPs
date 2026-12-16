# 影片伺服器實測清單

`mymcps-video` 的 mock 測試無法證明它能和真實供應商一起運作，這份清單列出需要手動驗證的檢查。操作方式見 [README.md](README.md)；撰寫規則見 [docs/agents/manual-testing.md](../agents/manual-testing.md)。

項目的結果不寫在這裡，每次執行另外記錄在 `runs/`。引用項目時寫 `video#N` 並附簡短描述。

## 設定檔範本

```toml
[video]
watch_model = "gemini/gemini-3.8-flash"
# max_returned_frames = 32        # extract_frames 一次最多附上幾張圖（預設 32）
```

測其他模型時，呼叫時傳 `model=...`，不必改設定檔。模型名稱以當時 LiteLLM 的模型表與帳號權限為準。

## 測試素材

影片不進 repo，每次現做。`ffmpeg` 用 `.venv` 裡 `imageio_ffmpeg` 附的那一個（`python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"`）。工具的路徑參數請給絕對路徑。

### `clip.mp4`：30 秒，顏色與聲音都有已知順序

每 5 秒換一個顏色：紅、綠、藍、黃、白、黑；前 15 秒有 440 Hz 的音調，之後靜音。

```bash
ffmpeg -y -f lavfi -i color=c=red:s=320x240:r=10:d=5 -f lavfi -i color=c=green:s=320x240:r=10:d=5 \
  -f lavfi -i color=c=blue:s=320x240:r=10:d=5 -f lavfi -i color=c=yellow:s=320x240:r=10:d=5 \
  -f lavfi -i color=c=white:s=320x240:r=10:d=5 -f lavfi -i color=c=black:s=320x240:r=10:d=5 \
  -f lavfi -i sine=frequency=440:duration=15 \
  -filter_complex "[0:v][1:v][2:v][3:v][4:v][5:v]concat=n=6:v=1:a=0[v];[6:a]apad=whole_dur=30[a]" \
  -map "[v]" -map "[a]" -c:v libx264 -pix_fmt yuv420p -c:a aac -t 30 clip.mp4
```

| 時間 | 顏色 | 聲音 |
|---|---|---|
| 00:00:00 | 紅 | 音調 |
| 00:00:05 | 綠 | 音調 |
| 00:00:10 | 藍 | 音調 |
| 00:00:15 | 黃 | 靜音 |
| 00:00:20 | 白 | 靜音 |
| 00:00:25 | 黑 | 靜音 |

### `inline.mp4`：約 12 MB，不需要重新編碼

```bash
ffmpeg -y -f lavfi -i "testsrc2=s=1280x720:r=25,noise=alls=30:allf=t" -f lavfi -i sine=frequency=440 \
  -t 2 -c:v libx264 -preset ultrafast -crf 28 -pix_fmt yuv420p -c:a aac inline.mp4
```

2 秒的雜訊影片，約 12.6 MB，小於 Gemini 的內嵌上限（20 MB），所以不剪時送出原檔。

### `noisy.mp4`：約 62 MB，壓縮後仍超過內嵌上限

```bash
ffmpeg -y -f lavfi -i "testsrc2=s=1280x720:r=25,noise=alls=30:allf=t" -f lavfi -i sine=frequency=440 \
  -t 10 -c:v libx264 -preset ultrafast -crf 28 -pix_fmt yuv420p -c:a aac noisy.mp4
```

10 秒的雜訊影片，原檔約 62 MB，重新編碼成 720 px 後約 35 MB，仍超過 20 MB，所以走 Files API。雜訊很難壓縮，所以才能用短片做出大檔案。

### `long3h.mp4`：約 3.05 小時，檔案很小

```bash
ffmpeg -y -f lavfi -i "color=c=black:s=64x48:r=1" -f lavfi -i anullsrc=r=8000:cl=mono \
  -t 11000 -c:v libx264 -g 600 -pix_fmt yuv420p -c:a aac -b:a 8k long3h.mp4
```

約 1 MB，用來測長度。工具對 Gemini 不設長度上限，由供應商判斷：#27 整支送出會被拒絕（依非官方資料不計 token 費）；#28 送出約 2.81 小時，要花錢。

## 清單

### 啟動與 `list_models`

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #1 | 啟動 | 用範本設定檔啟動伺服器，看 stderr 與 stdout | stderr 列出載入的檔案；stdout 沒有雜訊；不出現 Traceback | 無 |
| #2 | 工具清單 | `tools/list` | 有 `list_models`、`watch_video`、`extract_frames`、`video_info` | 無 |
| #3 | `list_models` | 呼叫 `list_models` | `watch` 用途顯示設定的模型；Gemini 模型的 `abilities` 含 `video_input`；沒有金鑰或端點 | 無 |
| #4 | 沒有金鑰 | 不設任何金鑰，用 `clip.mp4` 呼叫 `watch_video` | 一行可讀的錯誤，指出要在設定檔的 `[providers.<廠商>]` 寫 `api_key`，或設哪個環境變數，沒有 Traceback | 無 |
| #5 | 用途沒設定模型 | 設定檔不寫 `watch_model`，呼叫 `watch_video` | 錯誤訊息指出 `watch_model` 與 `[video]` 區段 | 無 |
| #6 | 壞輸入在呼叫模型之前被拒絕 | 不設金鑰，依序給：不存在的路徑、內容是文字的 `.mp4`、只有聲音的檔案（`.mp3`）、`https://www.youtube.com/watch?v=...`；對 `watch_video`、`extract_frames`、`video_info` 各試 | 各是可讀的輸入錯誤（不是缺金鑰），代表在呼叫模型之前就失敗；網址那一項說明它沒有提供影片檔並建議先下載；沒有 Traceback、記憶體位址或完整路徑 | 無 |
| #7 | 範圍不合理 | 對 `clip.mp4` 給 `start=60`、`start=20 end=10`、`start=abc`；`extract_frames` 另給 `times=[99]`、`count=0`、同時給 `times` 與 `count` | 各是可讀的錯誤，不是 Traceback | 無 |
| #8 | 模型不讀影片 | `watch_video` 的 `model` 給 `openai/gpt-4o` | 錯誤指出該模型不讀影片，並建議改設 `watch_model` 或用 `extract_frames`；沒有呼叫模型 | 無 |
| #9 | 啟動警告 | 設 `watch_model = "openai/gpt-4o"` 後啟動 | 啟動後數秒內 stderr 有一行警告（在握手之後，ADR 0008），指出 `watch_model` 需要能讀影片的聊天模型；伺服器照常啟動 | 無 |

### `video_info`

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #10 | 欄位正確 | `clip.mp4` | 長度約 30 秒、320×240、10 fps、codec `h264`、有聲音（`aac`）、`size_bytes` 與檔案大小一致；用播放器或 `ffmpeg -i` 對照 | 無 |
| #11 | URL 輸入 | 在 `clip.mp4` 所在資料夾執行 `python -m http.server 8099`，`source=http://127.0.0.1:8099/clip.mp4` | 成功；系統暫存資料夾裡找不到 `mymcps-dl-*` | 無 |
| #12 | 不需要模型 | 設定檔完全不寫模型，也不設金鑰，呼叫 `video_info` 與 `extract_frames` | 兩者都成功 | 無 |

### `extract_frames`

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #13 | 指定時間 | `clip.mp4`，`times=[2, 7, 12, 17]` | 回傳四張，每張圖前面有 `[00:00:02]` 這樣的時間；畫面依序是紅、綠、藍、黃；每張都存進輸出資料夾，路徑列在回應裡，檔名以序號開頭（`frame-01-…` 到 `frame-04-…`） | 無 |
| #14 | 預設張數 | `clip.mp4`，不給 `times` 與 `count` | 8 張，時間約 `00:00:02`、`00:00:06`、…（平均分布）；檔案都能開啟 | 無 |
| #15 | 超過附圖上限 | `clip.mp4`，`count=40` | 全部 40 張都存檔並列出；只附 32 張圖；回應說明另有 8 張沒附上，並指出可從路徑開啟 | 無 |
| #16 | 格狀圖 | `clip.mp4`，`count=32`，`grid=true` | 附上 2 張格狀圖（4×4）；每格左上角有清楚可讀的時間；個別幀仍存檔並列出 | 無 |
| #17 | 上限可調 | 設定 `max_returned_frames = 4`，`clip.mp4`，`count=10` | 只附 4 張圖，其餘列出；改成 `0` 時啟動就報設定錯誤 | 無 |
| #18 | 客戶端實際顯示 | 在 Claude Code 與 Inspector 各呼叫 `clip.mp4`、`count=32`，再在同一段對話裡多問一個問題 | 圖片以圖片顯示，不是一長串 base64 文字；沒有「超過 token 上限」之類的錯誤；下一輪對話仍正常。記錄客戶端、版本與張數；若失敗，記錄在幾張時開始失敗，並調整預設的 32 | 無 |

### `watch_video`

| ID | 檢查 | 步驟／輸入 | 預期 | 需求 |
|---|---|---|---|---|
| #19 | 基本詢問 | `clip.mp4`，`prompt="List the colours that appear, in order."` | 答案依序是紅、綠、藍、黃、白、黑 | `GEMINI_API_KEY`、會計費 |
| #20 | `start`／`end` | `clip.mp4`，`start=10 end=20`，同上 prompt | 只有藍與黃；沒有紅、綠、白、黑 | `GEMINI_API_KEY`、會計費 |
| #21 | 時間標記穩定 | `clip.mp4`，`timestamps=true`，`prompt="When does each colour start?"`，同一個請求連續跑 10 次 | 10 次都成功，答案裡都有 `[hh:mm:ss]`（含小時），各色起點與上表相差在 2 秒內；沒有任何一次是沒括號的時間（`00:05`）。記錄每次的實際格式。見 `video-manual-findings` 01 | `GEMINI_API_KEY`、會計費 |
| #22 | 時間從原影片算起 | `clip.mp4`，`start=10 timestamps=true`，`prompt="When does the first colour start?"` | 答案的時間約 `[00:00:10]`（誤差 2 秒內），不是 `[00:00:00]`；若模型寫成從 0 算起，工具已加上 10 秒，檢查是否變成約 `[00:00:20]`，記錄實際行為並開票 | `GEMINI_API_KEY`、會計費 |
| #23 | 模型聽得到聲音 | `clip.mp4`，`prompt="Is there any sound? When does it stop?"` | 答案說有音調，約在 15 秒停止 | `GEMINI_API_KEY`、會計費 |
| #24 | 小檔案送原檔 | `inline.mp4`（約 12 MB），`prompt="What is on screen?"` | 成功；（用 `ffmpeg` 重新編碼要花時間，所以也可看耗時：幾秒內送出，沒有重新編碼的等待） | `GEMINI_API_KEY`、會計費 |
| #25 | 超過內嵌上限走 Files API | `noisy.mp4`（壓縮後仍約 35 MB），`prompt="What is on screen?"` | 成功；上傳後等供應商處理完才提問；結束後用 `GET https://generativelanguage.googleapis.com/v1beta/files?key=...` 列檔案，沒有殘留 | `GEMINI_API_KEY`、會計費 |
| #26 | 等到可用才提問 | 同 #25，看 stderr 與耗時 | 不出現「file is not in an ACTIVE state」之類的錯誤；記錄實際等了幾秒。這證明「上傳後要等 ACTIVE」的假設與輪詢方式（每 2 秒）有效 | `GEMINI_API_KEY`、會計費 |
| #27 | 供應商說影片太長 | `long3h.mp4`（約 3.05 小時），任何 prompt | 工具不自己拒絕，送出後供應商拒絕；錯誤保留供應商的原文（含它算出的 token 數與上限），後面接兩個做法（`start`／`end` 分段、`extract_frames`）；供應商端沒有留下檔案。依非官方資料，供應商對 400 不收 token 費，但算進配額 | `GEMINI_API_KEY` |
| #28 | 接近極限的長影片收得下 | `long3h.mp4`，`end=10100`（約 2.81 小時），`prompt="What is on screen?"` | 成功（2026-11-28 對 `gemini-3.8-flash` 實測 2.9 小時被拒絕、2.81 小時成功）。若被拒絕，記錄供應商的訊息（極限隨模型與內容而變，工具不設固定上限） | `GEMINI_API_KEY`、會計費 |
| #29 | 暫存檔與供應商端的檔案都清乾淨 | 做完 #19 到 #28 後，看系統暫存資料夾的 `mymcps/work`，並列出供應商端的檔案 | 工作資料夾裡沒有殘留的檔案；供應商端沒有留下上傳的影片 | `GEMINI_API_KEY` |
