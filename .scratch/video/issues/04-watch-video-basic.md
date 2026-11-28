# 04: `watch_video` 基本版

**What to build:** agent 可以對影片問一個自由文字的問題，由 `watch_model` 讀影片後回答；整支影片以一個請求內嵌送出，從不切割（ADR 0005 的原則）。大檔案、時間標記不在這張。

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] `watch_video(source, prompt, start, end, model)` 註冊於 video server，使用 `watch_model`，可用 `model` 覆寫；沒有 `watch_model` 時錯誤指出設定名稱，而 `video_info` 與 `extract_frames` 不受影響
- [ ] `watch` 用途的需求改成「能讀影片的聊天模型」（只有圖片能力的模型不再符合）；啟動時只對已知不符合的模型發警告
- [ ] 已知不能讀影片的模型：立刻失敗，錯誤指出該模型，並建議 `extract_frames` 與改設 `watch_model`；能力未知的模型直接嘗試
- [ ] 驗證在任何模型呼叫之前（使用 01 的共用準備步驟）
- [ ] 有 `start`/`end` 時用 ffmpeg 在本機剪出範圍；剪過或檔案超過內嵌上限時重新編碼（高度最大 720 px、保留聲音並轉單聲道）；其餘情況送原檔，不重新編碼
- [ ] vendor 限制表（video 套件內，一處編輯）：目前含 Gemini 的內嵌上限；表裡沒有的 vendor 或沒設的限制視為未知，一律內嵌送出、不拒絕
- [ ] rate limit 錯誤帶出供應商要求的等待時間與是否永久，不在工具內重試
- [ ] 不寫任何檔案；暫存檔在成功與失敗時都被清除
- [ ] 測試涵蓋（in-memory MCP client、fake LiteLLM、`ffmpeg` marker）：小檔未剪時送出的是原檔；剪過時範圍與長度正確、高度受限、聲音保留；超過內嵌上限時重新編碼；已知不能讀影片的模型被擋、未知模型被嘗試；`model` 覆寫；未設定 `watch_model`；vendor 不在表中仍內嵌；驗證失敗不呼叫模型；`list_models` 顯示 Gemini 模型可讀影片；啟動警告只對已知不符合的模型；stdout 無輸出
