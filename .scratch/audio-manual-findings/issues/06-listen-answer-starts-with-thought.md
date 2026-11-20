# 06: `listen_audio` 的答案偶爾以「thought」開頭

**Status:** resolved

**Found by:** audio#28（時間從這段音訊的 0 秒算起），2026-11-17 重跑時。

## 觀察

用 `gemini/gemini-3.8-flash` 對 `speech-en.mp3` 問 "When does the first sentence start?"，答案有時是：

> thoughtThe first sentence starts at the very beginning of the audio, at [00:00:00] ...

多一個沒有分隔的「thought」。經過工具的 6 次呼叫有 3 次出現；直接呼叫 `litellm.acompletion` 重複幾次也會出現（4 次中 1 次、10 次中 1 次）。`message.reasoning_content` 與 `thinking_blocks` 都是空的，只有 `provider_specific_fields.thought_signatures`。

## 原因

不在 LiteLLM，也不在這個專案：直接用 HTTP 呼叫 Gemini 的 `generateContent`，同樣的問題會回

```json
[{"text": "thoughtThe first sentence starts at 00:0…", "thoughtSignature": "…"}]
```

也就是 API 自己在單一個、沒有標 `thought: true` 的 part 裡，把字面的「thought」接在答案前面（同一個請求多數時候是正常的）。LiteLLM 沒有分辨的依據，原樣當成內容。上一版寫的推測（LiteLLM 把思考標記併進內容）是錯的。

## 決定與處理

在 `LLMClient.complete` 對 Gemini 的答案去掉開頭「黏著下一個字」的 `thought`：後面緊接大寫字母、數字或 `*`、`[`、`(`、引號、`#`、`_` 才去。正常答案不會寫成這樣，所以不會誤傷「thought experiments…」（後面是空白）、「thoughtful」（後面是小寫）。只處理 Gemini，其他供應商不動。

- 驗證：真實 Gemini 連續呼叫 `listen_audio` 20 次，原始回覆有 3 次以 `thought` 開頭，工具回傳的答案 0 次。
- 單元測試：`tests/core/test_llm.py`（去掉黏著的前綴、保留正常的開頭、只對 Gemini）。

## 轉錄不受影響

`transcribe_audio` 的轉錄模型（`gemini/gemini-3.5-transcribe`）走另一條路（`atranscription`），沒有這個問題：對 `speech-en.mp3` 呼叫 30 次（20 次不開 `timestamps`、10 次開），模型的原始回覆與工具輸出都沒有以 `thought` 開頭，所以清除只放在 `complete`。

## 未驗證

- 若 Gemini 之後改成別的標記，這條規則不會處理；觀察到再說。
