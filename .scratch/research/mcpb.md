# 研究筆記：什麼是 .mcpb

> 本 repo 沒有存放研究筆記的既有慣例，因此選擇 `.scratch/research/` 作為位置（`.scratch/` 已用來放規格與票）。
> 查證日期：2026-11-30。只使用一手來源（`modelcontextprotocol/mcpb` 儲存庫、Anthropic 官方說明文件、MCP 官方文件）。
> 來源標記 [S1]..[S7] 對應文末 Sources。標示「未能確認」之處表示一手來源沒有寫。

## 簡短回答

`.mcpb`（MCP Bundle）是把「本機 MCP server 加上 `manifest.json`」打成單一 ZIP 的封裝格式，目的是讓使用者在 Claude Desktop 等桌面應用程式中一鍵安裝，不必自己編輯 JSON 設定檔 [S1]。它是舊名稱 `.dxt`（Desktop Extensions）改名而來 [S1]。manifest 支援 `node`、`python`、`binary`、`uv` 四種 server 類型；傳統 `python` 類型須把相依套件一起打包，且 README 明說無法可攜地打包編譯過的相依套件（例如 pydantic）[S1][S3]。對本 repo 而言，`.mcpb` 是「選用的另一種發佈/安裝管道」，不取代 pip 安裝；若要做，最可行的是 `uv` 類型，但本 repo 的 ffmpeg、Pillow 等相依是否能在該路徑運作，一手來源沒有答案，需要實測。

## (a) .mcpb 實體是什麼

- 一個 ZIP 壓縮檔，內含 server 檔案與 `manifest.json`；`manifest.json` 是唯一必要檔案 [S1]。
- 改名：`dxt` CLI 變成 `mcpb`，`.dxt` 變成 `.mcpb`，npm 套件 `@anthropic-ai/dxt` 移到 `@anthropic-ai/mcpb` [S1]。
- 儲存庫在 `modelcontextprotocol` 組織下，專案自述目標是讓本機 MCP server 能跨桌面應用程式移植，不限於 Claude [S1]。
- 簽章不會改變 ZIP：簽章附加在 ZIP 資料之後（`MCPB_SIG_V1` 與 `MCPB_SIG_END` 標記之間），所以未簽章與已簽章檔仍是合法 ZIP [S2]。

## (b) manifest.json

### 版本與必填欄位 [S3]
- 規格目前版本 `0.3`（文件標示最後更新 2025-12-02）。`uv` 類型的段落寫「v0.4+」且範例用 `manifest_version: "0.4"`，文件自身有版本不一致，細節未能確認有效值全集。
- 必填：`manifest_version`、`name`、`version`（semver）、`description`、`author`（其中 `name` 必填）、`server`。
- 常用選填：`display_name`、`long_description`、`icon`/`icons`、`repository`、`license`、`user_config`、`compatibility`、`tools`、`prompts`、`tools_generated`、`prompts_generated`、`localization`。連到外部服務處理使用者資料時須有 `privacy_policies`。
- 資源（resources）不在 manifest 宣告。

### server 類型 [S3][S1]
| type | 說明 |
|---|---|
| `node` | 相依放在 `node_modules` 內打包 |
| `python` | 相依須打包，放 `server/lib` 或 `server/venv` |
| `binary` | 自含的平台專用執行檔（Windows 自動補 `.exe`） |
| `uv` | 只放 `pyproject.toml`，由主機用 UV 安裝相依；不可含 `server/lib` 或 `server/venv`；`mcp_config` 可省略 |

### Python 如何打包 [S1][S3]
- 傳統 `python`：把套件放 `server/lib/`（或完整 `server/venv/`），並透過 `mcp_config.env` 的 `PYTHONPATH` 指向；`compatibility.runtimes.python` 用版本範圍字串，如 `">=3.8,<4.0"`。
- `server.entry_point` 是主檔路徑（`python`/`node`/`binary` 必填）。規格沒說在已有 `mcp_config` 時主機是否使用它，未能確認。
- `uv`：README 說 host 會下載對應 Python、建立隔離 venv、依 `pyproject.toml` 安裝相依，跨平台、使用者不需自備 Python [S1][S4]。官方 `hello-world-uv` 範例的 `mcp_config` 以 `uv run` 啟動，需 Python `>=3.10` [S4]。首次安裝是否需要網路、離線行為：一手來源未說明。

### mcp_config 與變數 [S3]
- `mcp_config` 含 `command`、`args`、`env`；`platform_overrides`（鍵如 `win32`、`darwin`）可覆寫。
- 變數：`${__dirname}`（安裝目錄）、`${HOME}`、`${DESKTOP}`、`${DOCUMENTS}`、`${DOWNLOADS}`、`${/}`（路徑分隔）、`${user_config.KEY}`。

### 使用者設定與 API key [S3][S5]
- `user_config` 型別：`string`、`number`、`boolean`、`directory`、`file`；屬性有 `title`、`description`、`required`、`default`、`multiple`（directory/file）、`sensitive`（string）、`min`/`max`。
- 收集 API key 的方式：宣告 `user_config.api_key` 並設 `sensitive: true`，再在 `mcp_config.env` 寫成 `${user_config.api_key}`。規格建議以環境變數傳遞祕密 [S3]。
- Anthropic 文件說敏感欄位由 Claude Desktop 用作業系統安全儲存區加密（macOS Keychain、Windows Credential Manager、Linux 的 keychain 管理員）[S5]。
- 與本 repo 的關係：repo 設定檔以 `MYMCPS_CONFIG` 指向 TOML，且 key 用 `${NAME}` 變數；`.mcpb` 的 `user_config` 欄位需映射成環境變數或設定檔路徑。這個對映方式是設計問題，一手來源沒有現成做法。

## (c) 安裝與建置

### 安裝 [S5][S1]
- 支援的用戶端：一手來源只明確指出 Claude（macOS 與 Windows 版）使用此程式碼做一鍵安裝，並說其他桌面 AI 應用程式「可以」採用，沒有列出其他用戶端 [S1]。Anthropic 支援文件沒有列出支援的 OS 版本，也未寫最低版本 [S5]。MCP 官方文件稱 Claude Desktop 有 macOS、Windows、Linux 版 [S6]，但該頁沒有提到 `.mcpb`；Linux 是否支援 `.mcpb` 未能確認。
- 步驟：Settings > Desktop app > Extensions「Manage」> Advanced settings > Extension Developer >「Install Extension…」，選 `.mcpb` [S5]。該文件未提到拖曳安裝。
- Team/Enterprise 的擁有者可上傳自訂擴充給團隊；也可管理允許清單/封鎖清單，機器層級政策會覆蓋應用程式內設定 [S5]。
- 更新：目錄內的擴充自動更新；私下散佈的需手動安裝新的 `.mcpb` [S5]。
- Claude Desktop 內建 Node.js；README 因此建議用 Node.js 以降低安裝摩擦 [S1][S5]。

### 建置 CLI（`npm install -g @anthropic-ai/mcpb`）[S1][S2]
- `mcpb init [dir]`：互動式產生 manifest（可選 Node.js、Python、Binary）。
- `mcpb validate <path>`：依 schema 檢查 manifest。
- `mcpb pack <dir> [output]`：驗證後排除開發檔並壓縮成 `.mcpb`（預設 `extension.mcpb`）；預設排除 `.git/`、`*.log`、`*.map`、`.env.local`、`package-lock.json` 等；可用 `.mcpbignore` 追加排除。
- `mcpb sign`、`verify`、`info`、`unsign`：見下節。`unpack` 在 CLI.md 沒有出現，未能確認。

## (d) 安全與簽章

- 簽章：X.509 PEM 憑證（建議含 Code Signing 用途）搭配相符的私鑰，簽名為 DER 編碼的 PKCS#7 SignedData，涵蓋簽章區塊以外的全部內容 [S2]。
- `mcpb sign` 選項：`--cert`、`--key`、`--intermediate`、`--self-signed`（自簽用於開發，正式用 CA 簽發）；`mcpb verify` 顯示憑證主體、發行者、有效期、指紋，自簽時警告 [S2]。
- Anthropic 支援文件說目錄中的擴充是「Anthropic-reviewed」，但沒有描述程式碼簽章或未簽章警告，也沒說簽章是否為必要 [S5]。Claude Desktop 對未簽章/自簽 bundle 的實際行為：未能確認。
- 擴充以使用者權限在本機執行（MCP 官方對本機 server 的說明同理：server 以使用者帳號權限執行）[S6]。MCP 文件另有 Local Server Security 頁建議安裝前檢查來源與固定版本 [S6]，我沒有展開閱讀該頁。

## (e) 對本 repo（Python、LiteLLM、ffmpeg、Pillow）的限制

以下為一手來源的事實，加上推論（標「推論」）：

1. 傳統 `python` 類型不能可攜地打包編譯過的相依，README 以 pydantic 為例 [S1][S4]。pydantic 是 MCP Python SDK 必需，LiteLLM 與 Pillow 同屬含編譯套件的相依（推論）。因此要在三個平台各自打包，或改用 `uv`。
2. `uv` 類型讓 host 在使用者機器上安裝相依，能避開預先打包編譯檔的問題 [S1][S4]。推論：`imageio-ffmpeg` 的內附 ffmpeg 二進位與 Pillow 輪子會在安裝時依平台下載；官方文件沒有驗證過這類相依，需實測。
3. `uv` 範例是以 `pyproject.toml` 啟動；本 repo 的 `requirements.txt` 是 pip constraints 檔，`uv` 路徑不會自動套用它（推論），LiteLLM 的精確版本固定（ADR 0003）需在 `pyproject.toml` 內另外處理。
4. 一個 `.mcpb` 只有一個 `manifest.json`，對應一組 `server`（規格結構如此）[S3]；本 repo 有三個獨立 server，推論為需三個 bundle（各自 `mymcps-image` 等入口）。
5. 平台：`compatibility.platforms` 可限制 `darwin`/`win32`/`linux`，`platform_overrides` 可按平台改指令 [S3]。`uv` 範例標明支援三平台 [S4]；`.mcpb` 是否在 Linux 版 Claude Desktop 可用未能確認。
6. 安裝摩擦：使用者需有 Claude Desktop（內建 Node，不內建 Python）[S5]；README 因此推薦 Node.js [S1]。`uv` 路徑下使用者是否需自行安裝 uv：`hello-world-uv` 文件未說明 [S4]，未能確認。
7. `manifest_version` 0.3 與 0.4 的差異、`uv` 類型何時正式進入規格，文件內部不一致 [S3]，應在動手前再查一次最新版。

結論（推論）：對 pip 使用者，現行的 `pip install` 加 `mymcps-*` 啟動方式不受影響；`.mcpb` 只是把「編輯 `claude_desktop_config.json`」換成「雙擊安裝並填表單」的選項，且可行性取決於 `uv` 類型的實測。

## (f) 版本與狀態（查證日：2026-11-30）

- 規格：manifest spec `0.3`，更新日 2025-12-02 [S3]；`uv` 段落使用 `0.4`。
- 儲存庫最新 GitHub release：`v2.1.2`，發佈於 2025-12-04 [S7]。我未檢查是否有之後的 tag 或 pre-release。
- 儲存庫約 2.2k stars、75 個開放 issue、32 個開放 PR（抓取當下）[S1]，仍在活躍維護。授權：新貢獻 Apache 2.0，既有程式碼 MIT [S1]。
- Anthropic 支援文件頁面日期 2026-03-16（搜尋結果摘要所示）[S5]。

## 資料處理說明

WebFetch 會以小模型摘要頁面，因此上述內容是摘要而非逐字轉錄。唯一一次摘要產生的 Python manifest 範例本文未收錄，因為無法確認它是規格原文；上面只保留欄位名稱與規格明文。建議動手實作前直接閱讀 MANIFEST.md 原文。

## Sources

- [S1] https://github.com/modelcontextprotocol/mcpb （README；另取自 https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/README.md）
- [S2] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/CLI.md
- [S3] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/MANIFEST.md
- [S4] https://github.com/modelcontextprotocol/mcpb/tree/main/examples （含 `hello-world-uv`：https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/README.md 與 manifest.json；examples 索引：https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/README.md）
- [S5] https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop.md （Anthropic 官方支援文件）
- [S6] https://modelcontextprotocol.io/docs/develop/connect-local-servers （MCP 官方文件）
- [S7] https://api.github.com/repos/modelcontextprotocol/mcpb/releases/latest
