# 把 Python MCP server 打包成 `.mcpb`（Claude Desktop，Windows/macOS）

調查日期：2026-12-01。mcpb repo 以 `main` 分支 commit `70fe3b3`（2026-04-22）為準，`@anthropic-ai/mcpb` package.json 版本 2.1.2。

來源規則：只用一手來源。repo 檔案用 `curl` 從 raw.githubusercontent.com 取得原文；GitHub issues 用 `gh api` 取得原文，並標出留言者的 `author_association`（`COLLABORATOR`/`CONTRIBUTOR` 是 Anthropic 維護者，如 `bryan-anthropic`、`joan-anthropic`、`MarshallOfSound`；`NONE` 是外部使用者，只當作回報，不當作官方說法）。Anthropic support 頁、engineering blog、`docs.astral.sh` 的 settings 頁與 modelcontextprotocol.io 的 debugging 頁是透過 WebFetch 讀的，**WebFetch 回傳的是摘要**，這幾處會註明「（摘要）」。

注意：Claude Desktop 本身是閉源的。repo 只公開了 Claude 使用的「manifest schema 與關鍵函式」（README：`src/index.ts` 是 "the code used by Claude for macOS and Windows to load and verify MCPB bundles"），**uv 的下載、venv 建立、process spawn 都在 Claude Desktop 內部，原始碼看不到**。

---

## A. `server.type = "uv"`

### A1. 必填欄位與官方範例

- `server.type` 的列舉在 0.4 schema 才加入 `"uv"`：`type: z.enum(["python", "node", "binary", "uv"])`；0.3 schema 只有 `["python", "node", "binary"]`。[src/schemas/0.4.ts](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/schemas/0.4.ts)、[src/schemas/0.3.ts](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/schemas/0.3.ts)
- 0.4 strict schema 的 `server`：`type`、`entry_point`、`mcp_config` **三者都必填**；`mcp_config` 裡 `command` 必填，`args`、`env`、`platform_overrides` 選填。[src/schemas/0.4.ts](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/schemas/0.4.ts)
- 頂層必填：`manifest_version`、`name`、`version`、`description`、`author`（含 `author.name`）、`server`。[MANIFEST.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/MANIFEST.md)
- MANIFEST.md 的 uv 段落列出的要求："Must include `pyproject.toml` with dependencies"、"Must NOT include `server/lib/` or `server/venv/`"、並說 "`mcp_config` is optional (host manages execution)"。[MANIFEST.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/MANIFEST.md)
- **矛盾與解法**：MANIFEST.md 說 `mcp_config` 選填，但 strict schema 要求必填，`mcpb validate`/`mcpb pack` 用 strict schema，所以沒有 `mcp_config` 會被拒（`server.mcp_config: Required`）。維護者在 #201 說明："The v0.4 schema requires `mcp_config` for all server types including UV"，並以 PR #206 把 `mcp_config` 加進範例（2026-04-05 merged）。[issue #201](https://github.com/modelcontextprotocol/mcpb/issues/201)。外部使用者另開 #263 指出 loose schema 是 optional、strict 是 required，仍 open。[issue #263](https://github.com/modelcontextprotocol/mcpb/issues/263) → **實務上一定要寫 `mcp_config`**。
- 官方範例 `examples/hello-world-uv/manifest.json` 的欄位：`manifest_version: "0.4"`、`name`、`display_name`、`version`、`description`、`author.name`、`icon`、`server.type: "uv"`、`server.entry_point: "src/server.py"`、`server.mcp_config.command: "uv"`、`server.mcp_config.args: ["run", "--directory", "${__dirname}", "src/server.py"]`、`compatibility.platforms: ["darwin","linux","win32"]`、`compatibility.runtimes.python: ">=3.10"`、`keywords`、`license`。[hello-world-uv/manifest.json](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/manifest.json)
- 該範例的 `pyproject.toml` 只有 `[project]`（`name`、`version`、`requires-python = ">=3.10"`、`dependencies = ["mcp>=1.0.0"]`），沒有 `[build-system]`；`.mcpbignore` 排除 `.venv/`、`__pycache__/`、`*.egg-info/`、`server/lib/`、`server/venv/` 等。[pyproject.toml](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/pyproject.toml)、[.mcpbignore](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/.mcpbignore)
- 第二個 uv 範例 `examples/file-manager-python`（也是 `type: "uv"`、`manifest_version: "0.4"`）示範 `user_config` 接到 `args` 與 `env`，並加 `compatibility.claude_desktop: ">=0.10.0"`。[file-manager-python/manifest.json](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/file-manager-python/manifest.json)
- `entry_point` 對 `uv` 型別預期是 `.py`，否則 `mcpb validate` 只給警告。[src/node/validate.ts](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/node/validate.ts)

### A2. `manifest_version` 0.3 還是 0.4

- MANIFEST.md 開頭寫 "Current version: `0.3`"（Last updated 2025-12-02），但同一份文件的 uv 段落寫 "(v0.4+)"，範例用 `"0.4"`。[MANIFEST.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/MANIFEST.md)
- 原始碼：`LATEST_MANIFEST_VERSION = "0.4"`、`DEFAULT_MANIFEST_VERSION = "0.3"`（`mcpb init` 新專案的預設）。[src/shared/constants.ts](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/shared/constants.ts)
- 0.3 與 0.4 schema 的差別只有兩處：註解與 `type` 列舉多了 `"uv"`（實際 diff 結果）。0.3.ts 開頭甚至仍寫 "WIP: This schema is under development"。
- **結論**：要用 `type: "uv"` 就必須 `manifest_version: "0.4"`（0.3 的 strict schema 會拒絕 `"uv"`）。文件的 "Current version: 0.3" 是沒更新的文字。

### A3. 使用者需要先裝 uv 嗎？

- 官方文字：README "Host application manages Python and dependencies automatically"、"Works cross-platform without user Python installation"。[README.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/README.md)；MANIFEST.md "No user Python installation required"。hello-world-uv README："Downloads the correct Python version for the user's platform"、"Creates an isolated virtual environment"。[hello-world-uv/README.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/README.md)
- uv 本身由誰提供：維護者 `bryan-anthropic`（COLLABORATOR）在 #203 說 "The UV binary download and checksum validation occurs within Claude Desktop's installation process" 以及 "Claude Desktop uses a system UV installation when one is available"。同 issue 回報者附的 Claude Desktop log：`[UV Discovery] System UV not found, downloading bundled version...`、`Downloading UV 0.9.7 for win32-arm64...`，下載網址是 GitHub releases。[issue #203](https://github.com/modelcontextprotocol/mcpb/issues/203)
- **結論**：不需要預裝 uv。Claude Desktop 先找系統 uv，找不到就從 GitHub releases 下載固定版本（回報時是 0.9.7，有內建 checksum 表）。
- 因此 manifest 裡 `"command": "uv"` 雖寫成裸名，實際上 Claude Desktop 會改用它找到/下載的 uv——**這點是推論**（log 與維護者說法支持，但看不到程式碼）。

### A4. 哪個 Claude Desktop 版本開始支援

- **未能確認**。沒有任何一手文件給最低版本。官方範例的 `compatibility.claude_desktop` 寫 `">=0.10.0"`，但那是沿用舊範例，不是 uv 的最低版本。support 頁只說 "Ensure you're running the latest version of Claude Desktop"（摘要）。[support 文章](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop)
- 間接線索：#203 回報者用 Claude Desktop v1.1.5749 時已有 uv 下載流程（外部回報，非官方）。維護者 joan-anthropic 於 2025-11-25 仍說 uv 是「proposed approach」，2026-03 bryan-anthropic 才說 "this is now supported"。[issue #22](https://github.com/modelcontextprotocol/mcpb/issues/22)、[issue #84](https://github.com/modelcontextprotocol/mcpb/issues/84)

### A5. 第一次啟動需要網路嗎

- 需要（推論，但依據很強）：uv 可能要下載（#203）、Python 依 uv 預設會自動下載（uv 文件："By default, uv will automatically download Python versions if they cannot be found on the system"）[docs: python-versions](https://docs.astral.sh/uv/concepts/python-versions/)，依賴從 index 安裝（bundle 內不含套件）。
- 時間點：維護者說依賴 "resolves them at install time"（#9、#17、#22）[issue #17](https://github.com/modelcontextprotocol/mcpb/issues/17)；但官方範例的啟動指令是 `uv run`，uv 文件說 `uv run` 每次執行前都會 lock 並 sync（"when `uv run` is used, the project is locked and synced before invoking the requested command"）[docs: sync](https://docs.astral.sh/uv/concepts/projects/sync/)。所以安裝時是否預先 sync、之後離線啟動是否會因為 `uv run` 檢查 lock 而失敗：**未能確認**（Claude Desktop 內部行為）。

### A6. venv 建在哪裡

- uv 文件：project environment 是 "a `.venv` directory next to the `pyproject.toml`"，除非設定 `UV_PROJECT_ENVIRONMENT`。[docs: layout](https://docs.astral.sh/uv/concepts/projects/layout/) 官方範例用 `uv run --directory ${__dirname}`，所以（推論）venv 會在解壓後的 extension 目錄裡的 `.venv`。
- uv cache 預設在 Windows `%LOCALAPPDATA%\uv\cache`、Unix `$XDG_CACHE_HOME/uv` 或 `$HOME/.cache/uv`。[docs: cache](https://docs.astral.sh/uv/concepts/cache/)
- extension 解壓目錄的實際路徑、Claude Desktop 是否另設 `UV_PROJECT_ENVIRONMENT`/`UV_CACHE_DIR`/`UV_PYTHON_INSTALL_DIR`：**未能確認**（support 頁沒寫安裝位置，摘要）。

### A7. 依賴怎麼解析？有沒有吃 `uv.lock`？

- 官方文件只講 `pyproject.toml`（"dependencies are declared in `pyproject.toml` and installed by the host application using UV"）[MANIFEST.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/MANIFEST.md)。repo 內沒有任何地方提到 `uv.lock`；issues 搜尋 "uv.lock"、"lock file" 沒有結果。
- `mcpb pack` 預設排除清單只有 `package-lock.json`、`yarn.lock`，**不排除 `uv.lock`**，所以放在目錄裡就會被打包。[src/node/files.ts](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/node/files.ts)、[CLI.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/CLI.md)。但官方 `file-manager-python` 範例的 `.mcpbignore` 刻意排除了 `uv.lock`。[file-manager-python/.mcpbignore](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/file-manager-python/.mcpbignore)
- uv 本身的行為：`uv run` 會讀既有的 `uv.lock`；只要 lock 與 `pyproject.toml` 的 metadata 相符就維持鎖定版本；`--locked` 在 lock 過期時報錯而不改寫，`--frozen` 直接用 lock 不檢查。[docs: sync](https://docs.astral.sh/uv/concepts/projects/sync/)
- 另一個釘版本的方式：`pyproject.toml` 的 `[tool.uv] constraint-dependencies`，"Constraints to apply when resolving the project's dependencies"，`uv lock`/`uv sync`/`uv run` 都會從 workspace root 的 `pyproject.toml` 讀（摘要）。[docs: settings](https://docs.astral.sh/uv/reference/settings/#constraint-dependencies)
- **結論（推論）**：如果 Claude Desktop 真的照 `mcp_config.args` 執行 `uv run`，那把 `uv.lock` 放進 bundle 並在 args 加 `--frozen`（或 `--locked`）就能得到精確版本。Claude Desktop 是否照 `mcp_config.args` 原樣執行 uv 型別（MANIFEST.md 說 "host manages execution"，暗示它可能忽略或改寫）**未能確認**。`constraint-dependencies` 寫在 `pyproject.toml`，不依賴 args，較不受這個不確定性影響（仍是推論）。

### A8. 能從 git URL 安裝，還是原始碼要在 bundle 內？

- mcpb 文件沒有提到 git 依賴，也沒有禁止。uv 支援 git 依賴：`[tool.uv.sources]` 寫 `httpx = { git = "https://github.com/encode/httpx", tag = "0.27.0" }`，或 PEP 508 `"httpx @ git+https://..."`。[docs: dependencies](https://docs.astral.sh/uv/concepts/projects/dependencies/)
- 使用者機器上是否需要 git、Claude Desktop 是否允許：**未能確認**。
- 官方範例的模式是原始碼放在 bundle 內（`src/server.py`），`pyproject.toml` 沒有 `[build-system]`，所以 uv 不會把專案本身當套件安裝（推論，依 uv 對非 package 專案的處理）。若要用 console script `mymcps-image` 這類 entry point，需要專案本身可被安裝（有 `[build-system]`），或者 `entry_point` 指向一個 `.py` 檔直接啟動——後者與官方範例一致。

### A9. 已知問題

- **#203（closed）**：ARM64 Windows 上 Claude Desktop 內建的 uv 0.9.7 checksum 過期，所有 uv 型別 extension 都裝不起來；維護者確認並轉給 Desktop 團隊，暫時解法是系統安裝 uv（`winget install astral-sh.uv`）。[issue #203](https://github.com/modelcontextprotocol/mcpb/issues/203)
- **#263（open）/ #201（closed）**：strict 0.4 schema 要求 `mcp_config`（見 A1）。
- **#217（closed）**：`platform_overrides.<os>.env` 會整個取代 base `env`，使 `${user_config.*}` 的 env 消失；維護者確認是 mcpb 函式庫的 bug，PR #221 於 2026-04-13 merged，但維護者說 Claude Desktop 要等後續更新才會帶到。[issue #217](https://github.com/modelcontextprotocol/mcpb/issues/217)
- **#291（closed）**：外部使用者回報 uv extension 的 env 沒有傳給 server，後來自己留言 "This has been fixed in Claude Desktop"（非官方說法）。[issue #291](https://github.com/modelcontextprotocol/mcpb/issues/291)
- **#9（open）**：維護者承認 "the UV approach sidesteps this for pure Python packages but doesn't address native extensions that need platform-specific wheels"；但在 #17 同一位維護者又說 uv "handles pure Python packages and packages with native extensions (since wheels are resolved for the target platform)"。兩句說法不一致；MANIFEST.md 則明寫 uv "Handles compiled dependencies (pydantic, numpy, etc.)"。[issue #9](https://github.com/modelcontextprotocol/mcpb/issues/9)、[issue #17](https://github.com/modelcontextprotocol/mcpb/issues/17)
- 專門針對 pydantic-core、Pillow 在 uv 型別下失敗的 issue：搜尋 "pydantic"、"uv"、"Windows uv" **沒有找到**。

---

## B. `server.type = "python"`

- **依賴打包方式**：README "Bundle all required packages in `server/lib/` directory" 或 "bundle a complete virtual environment in `server/venv/`"，並 "Set `PYTHONPATH` to include bundled packages via `mcp_config.env`"。[README.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/README.md)
- MANIFEST.md 的 Python 範例：`"command": "python"`、`"args": ["${__dirname}/server/main.py"]`、`"env": {"PYTHONPATH": "${__dirname}/server/lib"}`。[MANIFEST.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/MANIFEST.md)
- **Python 直譯器由誰提供**：Claude Desktop **不提供**。README："Node.js ships with Claude for macOS and Windows, which means your bundle will work out-of-the-box for users without requiring them to install additional Python runtimes (or you to package them manually)"。[README.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/README.md) support 頁也只說內建 Node.js（摘要）。[support 文章](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop) 外部回報顯示 Desktop 會偵測系統 Python，沒有就標示 "not compatible"（#84、#96 外部回報），`command: "python"` 在只有 `python3` 的機器上會 `spawn python ENOENT`（#64 外部回報）；維護者對這些的回答都是改用 `uv` 型別。[issue #84](https://github.com/modelcontextprotocol/mcpb/issues/84)、[issue #64](https://github.com/modelcontextprotocol/mcpb/issues/64) → 使用者必須自己有 Python，且 `command` 的名字要在 PATH 上找得到。
- **官方對 compiled deps 的說法**：README "**Limitation**: Cannot portably bundle compiled dependencies (e.g., pydantic, which the MCP Python SDK requires)"；hello-world-uv README 說 python 型別 "Only works with pure Python (no compiled deps)"。[README.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/README.md)、[hello-world-uv/README.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/README.md)
- **bundled venv**：維護者在 #9 承認 "Python venvs are not portable (symlinks, absolute shebangs, platform-specific native modules)"，並稱 uv 是 "current recommended pattern"。[issue #9](https://github.com/modelcontextprotocol/mcpb/issues/9)
- **每個平台一個 bundle 是否被接受**：維護者 joan-anthropic 在 #93："if your dependencies are platform-dependent, you'll need to declare that in `compatibility.platforms` in your manifest.json. We recognize per-platform distributions are non-ideal"。[issue #93](https://github.com/modelcontextprotocol/mcpb/issues/93) 維護者在 #10 也把「Multiple MCPBs — one per platform/arch combo, with `compatibility.platforms` narrowed to a single target」列為已出現的做法之一，並說沒有任何 manifest 版本有 CPU 架構欄位。[issue #10](https://github.com/modelcontextprotocol/mcpb/issues/10)
- **一個 bundle 帶多平台 wheels**：spec 沒有這個機制。可用的工具只有 `mcp_config.platform_overrides`（依 `process.platform` 鍵：`win32`/`darwin`/`linux`），可以讓不同 OS 用不同 `env`（例如不同 `PYTHONPATH`）；Desktop 的合併程式見 [src/shared/config.ts](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/shared/config.ts)。但沒有架構（x64/arm64）維度（#10）。官方沒有示範或背書「一個 bundle 放多平台 lib」——**未能確認**是否可行，屬推論可行但無官方說法；且還要求 Python 小版本一致（compiled wheels 綁定 CPython ABI），這是一般 Python 知識，非本次來源。

---

## C. 環境變數

- **mcpb 原始碼**：`getMcpConfigForManifest` 只產生 `command`/`args`/`env`（manifest 的值加變數代換），沒有決定要不要繼承父行程環境。[src/shared/config.ts](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/shared/config.ts) 實際 spawn 在 Claude Desktop 裡，看不到。
- **MCP 官方 debugging 文件**（針對 `claude_desktop_config.json` 啟動的 stdio server，說 "the same principles apply to any stdio-based MCP client"）："MCP servers launched over stdio inherit only a limited subset of environment variables automatically (the exact set is platform-dependent)"。[modelcontextprotocol.io debugging](https://modelcontextprotocol.io/legacy/tools/debugging)（WebFetch，此頁回傳了原文）
- MCP TypeScript SDK 的 stdio client 預設繼承清單（Windows）：`APPDATA`、`HOMEDRIVE`、`HOMEPATH`、`LOCALAPPDATA`、`PATH`、`PROCESSOR_ARCHITECTURE`、`SYSTEMDRIVE`、`SYSTEMROOT`、`TEMP`、`USERNAME`、`USERPROFILE`、`PROGRAMFILES`（v1.x），main 分支另加 `COMSPEC`、`PATHEXT`、`PROGRAMDATA`、`WINDIR` 等；Unix：`HOME`、`LOGNAME`、`PATH`、`SHELL`、`TERM`、`USER`。[typescript-sdk v1.x stdio.ts](https://raw.githubusercontent.com/modelcontextprotocol/typescript-sdk/v1.x/src/client/stdio.ts)
- **Claude Desktop 對 `.mcpb` extension 是否用這套清單、是否傳 `MYMCPS_CONFIG`/`GEMINI_API_KEY` 這類使用者自訂環境變數**：**未能確認**。沒有任何一手來源直接回答。依 MCP 文件與 SDK 的預設，推論是**自訂變數不會被繼承**，`USERPROFILE`/`HOME`/`LOCALAPPDATA`/`PATH` 會。要可靠就必須透過 `mcp_config.env` 明確給。另外 Windows 上 Claude Desktop 若是 MSIX 安裝，子行程受 MSIX 隔離影響的外部回報見 [issue #223](https://github.com/modelcontextprotocol/mcpb/issues/223)（未細讀，外部回報）。
- **`${HOME}` 可否用**：在 `mcp_config` 裡可以。MANIFEST.md 列出 `${__dirname}`、`${HOME}`、`${DESKTOP}`、`${DOCUMENTS}`、`${DOWNLOADS}`、`${pathSeparator}`/`${/}`。[MANIFEST.md](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/MANIFEST.md) 程式碼裡這些來自呼叫端傳入的 `systemDirs`（由 Claude Desktop 提供）。外部回報 #217 說同一個 env 區塊中 `${HOME}` 有正確代換。engineering blog 另提到 `${TEMP}`（摘要）。[Anthropic engineering blog](https://www.anthropic.com/engineering/desktop-extensions)
- 限制：`${HOME}` 寫在 `user_config` 的 `default` 裡時，Claude Desktop 不會二次代換（外部回報，open）。[issue #251](https://github.com/modelcontextprotocol/mcpb/issues/251) 但維護者 MarshallOfSound 曾建議在 `default` 用 `${HOME}`（2025-07）。[issue #37](https://github.com/modelcontextprotocol/mcpb/issues/37) 兩者衝突，**未能確認**目前行為。`~` 不會展開（"that's a shell thing"，同 #37）。

---

## D. `sensitive: true`、預設空白、使用者沒填

依 [src/shared/config.ts](https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/shared/config.ts) 的程式邏輯（這是 Claude Desktop 使用的函式，但 Desktop 怎麼儲存「沒填」看不到）：

1. 先把 manifest 中有 `default` 的欄位放進 `mergedConfig`（`configOption.default !== undefined`），再用使用者設定覆蓋。
2. 每個值變成變數 `user_config.<key>`：字串用 `String(value)`、布林轉 `"true"/"false"`。
3. 代換時只取代**有在變數表裡的** key；不在表裡的 `${user_config.x}` 在字串裡**原樣保留**（陣列中的單一 token 也是 "Variable not found, keep original"）。

因此：

- 有寫 `"default": ""` → 變數表裡有 `""` → env 得到**空字串**。
- 沒寫 `default`、使用者也沒填，且 Desktop 不存這個 key → env 得到**字面字串 `${user_config.api_key}`**（不是缺少變數、也不是空字串）。這是依程式碼推論。
- 使用者清空欄位、Desktop 存成 `""` → 空字串。Desktop 實際存什麼：**未能確認**。
- `required: true` 的欄位若是 `undefined`/`null`/`""`，`getMcpConfigForManifest` 回傳 `undefined`（server 不會啟動，log "missing required configuration"）。
- 已知 bug：值裡含 `$` 時 `String.replace` 的替換樣式可能破壞值（外部回報，open）。[issue #258](https://github.com/modelcontextprotocol/mcpb/issues/258)
- `sensitive` 只影響儲存與 UI：維護者說用 Electron `safeStorage` 加密、金鑰在 Keychain（"Claude Safe Storage"）。[issue #41](https://github.com/modelcontextprotocol/mcpb/issues/41) support 頁："Claude Desktop will automatically encrypt these values using the operating system's secure storage"（摘要）。外部回報 sensitive 值在環境變數面板以明文顯示（open）。[issue #244](https://github.com/modelcontextprotocol/mcpb/issues/244)

**對 server 的建議（推論）**：把 `""` 和以 `${user_config.` 開頭的值都當作「未設定」；或給所有選填 sensitive 欄位明確 `"default": ""`，讓結果固定是空字串。

---

## 建議：uv 還是 python（**以下為推論，不是來源的說法**）

對 `mymcps-image`：依賴 `mcp` 2.x（pydantic / pydantic-core，compiled）、`Pillow`（compiled）、`litellm`（及其 compiled 傳遞依賴）。

- **選 `uv`**。理由：
  - `python` 型別官方明說 compiled deps（點名 pydantic）不可攜，且使用者必須自己有正確版本的 Python 在 PATH 上；要支援 Windows + macOS（含 arm64/x64）就得出多個 bundle，維護者自己也說 "non-ideal"。
  - `uv` 型別由 Claude Desktop 提供 uv 與 Python，wheels 在使用者機器上依平台解析，是維護者目前在所有相關 issue 中推薦的方向。
- 做法要點：
  - `manifest_version: "0.4"`，`server.type: "uv"`，一定寫 `mcp_config`（`command: "uv"`、`args: ["run", "--directory", "${__dirname}", ...]`）。
  - 為了守住 ADR 0003 的 LiteLLM 精確版本：在 `pyproject.toml` 加 `[tool.uv] constraint-dependencies`（由 `requirements.txt` 轉來），並把 `uv.lock` 一起打包、args 加 `--frozen`。constraint 寫在 `pyproject.toml`，即使 Desktop 不照 args 執行也仍有效。
  - 原始碼放進 bundle（不要靠 git URL），`entry_point` 指向一個小的 `.py` 啟動檔呼叫 `mymcps.image` 的 main，與官方範例一致。
  - 不要依賴使用者的 `MYMCPS_CONFIG`/`GEMINI_API_KEY` 環境變數：用 `user_config`（`type: "file"` 給設定檔、`sensitive: true` 給 key）經 `mcp_config.env` 傳入，server 端把空字串與未代換的 `${user_config.…}` 視為未設定。
  - 風險：首次需要網路（uv、Python、PyPI）；litellm 依賴樹大，首次安裝會久；ARM64 Windows 曾有 uv checksum 問題（#203）。上線前應在乾淨的 Windows 與 macOS 實機各裝一次驗證（列入 `docs/manual-testing/`）。

---

## 未能確認清單

1. 支援 `uv` 型別的最低 Claude Desktop 版本。
2. Claude Desktop 對 uv 型別是否照 `mcp_config.args` 原樣執行（因此 `--frozen` 是否有效）、是否在安裝時就 sync、離線啟動是否可行。
3. extension 解壓位置與 venv 實際位置、Desktop 是否設定 `UV_*` 環境變數。
4. git URL 依賴在 uv 型別下是否可用、使用者是否需要 git。
5. Claude Desktop 給 extension server 的環境是否繼承使用者自訂環境變數（只能從 MCP 文件與 TS SDK 預設推論：不繼承）。
6. 使用者把選填 sensitive 欄位留白時 Desktop 存 `""` 還是不存（決定 server 收到空字串還是字面 `${user_config.x}`）。
7. `${HOME}` 在 `user_config.default` 內是否代換（#37 維護者說可以、#251 外部回報說不行）。
8. pydantic-core、Pillow 在 uv 型別下的實際相容性：沒有相關 issue，也沒有官方測試報告。
9. 一個 `python` 型別 bundle 內放多平台 wheels（用 `platform_overrides` 切 `PYTHONPATH`）是否被官方接受。
