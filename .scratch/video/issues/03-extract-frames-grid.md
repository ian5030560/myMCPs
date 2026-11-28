# 03: `extract_frames` 的格狀圖

**What to build:** agent 可以要求把多張幀合成格狀圖（contact sheet），用少量圖片看完很多時間點，每一格標上時間。

**Blocked by:** 02

**Status:** resolved

- [x] `extract_frames` 新增 `grid` 開關；開啟時每 16 張（4×4）合成一張圖，每格標上 `[hh:mm:ss]`
- [x] 附上的是格狀圖，數量同樣受 `max_returned_frames` 限制；個別幀仍然存檔並列出時間與路徑
- [x] 最後一張不足 16 格時版面仍正確，不拉伸也不留下錯誤的標籤
- [x] 格狀圖本身也存進輸出資料夾，路徑列在回應中
- [x] 測試涵蓋：16 張剛好一張、17 張兩張、單張、每格標籤內容、受上限限制、個別幀仍存檔、版面計算（純函式）
