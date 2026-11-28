# 01: `video_info` 與影片輸入準備

**What to build:** agent 可以對一支影片（本機路徑或 http(s) URL）呼叫 `video_info`，得到長度、檔案大小、解析度、fps、影片 codec，以及有沒有聲音（含聲音的 codec）。不呼叫模型，video server 沒設任何 `*_model` 也能用。這張同時做出之後所有 video 工具共用的「解析輸入並驗證」步驟（見 spec）。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `video_info(source)` 註冊於 video server，回傳 duration、size、resolution、fps、video codec、有無音軌（及其 codec）
- [ ] 共用的準備步驟：解析輸入（路徑或 http(s) URL，URL 下載到暫存並在用完後清除）、用 ffmpeg 驗證；不可讀、沒有影片串流、網址不是影片（例如網頁）時，在任何模型呼叫之前失敗
- [ ] 網址不是影片時，錯誤說明該網址沒有提供影片檔，並建議先自行下載（不特別處理 YouTube）
- [ ] 共用 ffmpeg 包裝的媒體資訊補上 fps、codec、檔案大小；既有呼叫端行為不變
- [ ] `video_info` 在沒有任何模型設定的伺服器上可用；`list_models` 行為不變
- [ ] 暫存檔在成功與失敗時都被清除
- [ ] 測試涵蓋（經由 in-memory MCP client，用 ffmpeg 的測試來源產生影片，標 `ffmpeg` marker）：每個欄位、有聲與無聲、URL 輸入、非影片 URL、無影片串流、不可讀檔案、暫存檔清除、匯入 video server 不載入 litellm
