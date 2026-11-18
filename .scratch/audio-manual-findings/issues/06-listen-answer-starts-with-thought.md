# 06: `listen_audio` 的答案偶爾以「thought」開頭

**Status:** needs-triage

**Found by:** audio#28（時間從這段音訊的 0 秒算起），2026-11-17 重跑時。

## 觀察

用 `gemini/gemini-3.8-flash` 對 `speech-en.mp3` 問 "When does the first sentence start?"，答案有時是：

> thoughtThe first sentence starts at the very beginning of the audio, at [00:00:00] ...

多一個沒有分隔的「thought」。對同一個問題直接呼叫 `litellm.acompletion`（不經過這個專案的程式碼）4 次，有 1 次是 `'thoughtThe first sentence starts at 00:00.'`，其餘 3 次正常；`message.reasoning_content` 都是 `None`，`completion_tokens_details.reasoning_tokens` 約 66 到 101。經過工具的 6 次呼叫裡有 3 次出現，所以頻率大約三到五成，不穩定。

## 原因（推測，未驗證）

模型開了思考（回報有 reasoning tokens），LiteLLM 把 Gemini 回應裡標為思考的部分的標記（字面上的 `thought`）併進了 `content`。專案的 `completion_text` 只取 `content` 並 `strip`，所以原樣交給呼叫端。沒有查 LiteLLM 的原始碼或回應內容確認。

## 待決定

- 是否在 `completion_text` 去掉開頭的 `thought`（會誤傷以「thought」開頭的正常答案，例如「Thought experiments are…」；只有緊黏後一個字、且回應回報有 reasoning tokens 時才去，也許可行）。
- 還是不處理，回報給 LiteLLM，在 README 記為已知行為。
- 轉錄（`transcribe_audio`）走另一條路，是否受影響沒有查。
