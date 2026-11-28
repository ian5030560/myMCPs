# 02: `extract_frames` 基本版

**What to build:** agent 可以從影片抽出幀並直接看，不經過任何模型。所有幀都存到輸出資料夾；回應列出每張的 `[hh:mm:ss]` 與路徑；一次最多附上有限數量的圖片，其餘只列出。

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] `extract_frames(source, times | count, start, end, max_side)` 註冊於 video server，不需要 `watch_model`
- [ ] `times` 為整支影片的時間點；`count` 為在 `start`/`end` 範圍內平均抽幀；兩者同時給為錯誤；都沒給等於 `count=8`；`max_side` 預設 768
- [ ] 抽幀張數不設上限，每一張都存進輸出資料夾，抽自原影片而非重新編碼的副本
- [ ] 回應依時間順序列出每張的 `[hh:mm:ss]` 與路徑；附上的圖片前面各有一行該張的時間
- [ ] 附上圖片的數量上限預設 32，由 `[video]` 區段的新欄位 `max_returned_frames` 設定；超過時在整個清單中平均挑出附上，其餘只列時間與路徑，並註明有幾張未附上、可從路徑開啟
- [ ] 欄位值不合法（非正整數等）時，啟動驗證回報明確錯誤
- [ ] 時間點超出影片長度、`start`/`end` 不合理時，在抽幀前失敗
- [ ] 測試涵蓋：`times`、`count`、兩者皆給、兩者皆無；每張圖前的時間；超過上限時附上的張數與平均挑選、未附上的註記；上限可設定；所有幀都已存檔；範圍錯誤；暫存檔清除
