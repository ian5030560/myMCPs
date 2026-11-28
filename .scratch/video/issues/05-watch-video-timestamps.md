# 05: `watch_video` 的時間標記

**What to build:** agent 可以要求模型在答案中以 `[hh:mm:ss]` 標示它描述的時刻，時間一律相對於原影片，即使用了 `start`。

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] `watch_video` 新增 `timestamps`（預設關）；開啟時提示模型標出所描述的時刻
- [ ] 答案中模型引用的時間（含 `[a-b]` 範圍）依 `start` 位移，換算回原影片的時間
- [ ] 開啟 `timestamps` 但答案沒有任何時間時，回傳明確錯誤並說明如何繼續；關閉時答案原樣回傳，不被改寫
- [ ] audio 的時間格式化與位移工具移到兩個伺服器都能使用的位置，audio 行為與既有測試完全不變
- [ ] 測試涵蓋：`start` 位移、範圍位移、無時間時的錯誤、關閉時不動答案、audio 既有測試仍全數通過
