# 07: README、手動測試清單與 spec 收尾

**What to build:** 使用者能從 README 知道 video server 怎麼設定與使用；真實供應商才能證明的行為有一份手動測試清單；其他文件記錄這次設計解決了什麼。

**Blocked by:** 02, 03, 05, 06

**Status:** ready-for-agent

- [ ] README 新增 video 一節：三個工具、`watch_model` 與 `max_returned_frames` 的設定、限制與錯誤說明、`generate_video` 等「之後再做」的項目
- [ ] 依 `docs/agents/manual-testing.md` 新增 `docs/manual-testing/video.md`，編號 `#N` 穩定，內容涵蓋 spec 列出的項目：真實 Gemini 內嵌提問、需要檔案 API 的大檔（等待與刪除）、約 3 小時上限的錯誤、帶 `start` 的真實 `timestamps` 提問、真實客戶端顯示 32 張圖與格狀圖的情況、已知不能讀影片的模型、stdio 啟動；並驗證 spec 中未實測的事實（內嵌約 20 MB、檔案 2 GB、約 3 小時、需等 ACTIVE、YouTube 網址被當網頁抓取）
- [ ] audio 的手動測試清單新增一項：確認 `transcribe_audio` 能直接吃影片檔（mp4）
- [ ] config-file spec 中延後給 video 設計的「強制選影片或抽幀路線的參數」標記為已解決：只有一條路線，抽幀是代理自己的工具
- [ ] 測試涵蓋：`tests/docs` 的檢查（清單格式、編號）仍通過；README 與 spec 的連結不壞
