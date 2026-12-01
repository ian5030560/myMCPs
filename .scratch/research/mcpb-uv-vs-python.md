# 研究筆記：MCPB `server.type = "uv"` 與 `"python"` 比較（以 `mymcps-image` 為對象）

> 查證日期：2026-12-01。前置筆記：`.scratch/research/mcpb.md`、`.scratch/research/uv-and-mcpb-uv-type.md`（本篇不重複其內容，只補足與更正）。
> 取得方式：mcpb 儲存庫的檔案、issue、PR 都用 `curl` 取 raw 檔或 GitHub API JSON，逐字閱讀；uv 文件取 `astral-sh/uv` 的 `docs/*.md` 原始檔與 docs.astral.sh 的 HTML（以程式抽字後 grep）；Anthropic 文件取 `claude.com/docs/*.md` 與 support.claude.com 的 HTML；PyPI 用 JSON API。沒有使用小模型摘要。
> 標記：[M*] mcpb 儲存庫的檔案，[I*] mcpb issue/PR（只作為「有人回報」或維護者說法的證據，不等於規格），[U*] uv 官方文件，[A*] Anthropic 官方文件，[P*] PyPI，[Py*] Python 官方文件。「推論」是我的判斷；「未能確認」表示一手來源沒有寫。

## 簡短結論

- `uv` 類型需要 `manifest_version: "0.4"`（0.3 的 schema 的 `server.type` 列舉不含 `uv`）[M3][M4]。目前 Claude Desktop 接受 0.4（2026-03 的 Windows 回報已走到安裝階段 [I3]；2026-11-24 的 Claude Desktop 版本說明還在調整「Python desktop extensions」的行為 [A3]）。
- `uv` 類型下，Claude Desktop 先找系統上的 uv，找不到就自己從 GitHub 下載固定版本的 uv [I3]；之後由 uv 下載 Python 與套件。安裝、重新安裝與啟動都要能連到套件索引和 Python 下載來源 [A3]。使用者不必自己安裝 Python 或 uv。
- 釘版：`mcp_config` 是我們自己寫的 `uv run ...` 指令 [M5]，所以可以在 bundle 裡附 `uv.lock` 並加 `--frozen`，也可以在 bundle 的 `pyproject.toml` 寫 `[tool.uv] constraint-dependencies` [U1][U3][U5]。這兩種都是 uv 本身的行為，主機會不會照我們的參數執行，有 issue 間接佐證 [I6]，但沒有規格明文。
- `python` 類型：Claude Desktop 不內建 Python（只內建 Node.js）[A1][A2]，所以要用使用者自己的 `python`。我們的相依有多個 `cp310` 專用的編譯 wheel（pydantic-core、Pillow、tiktoken、pywin32），bundle 只能在「同 OS、同 CPU 架構、同 Python 小版本」上運作 [P1][I1]。維護者承認「每個平台各做一個 bundle、用 `compatibility.platforms` 限縮」是一種做法 [I4][I5]，但 schema 沒有 CPU 架構欄位，也沒有辦法保證使用者的 Python 版本。
- 建議（推論）：用 `uv` 類型，bundle 內附 `uv.lock` 並以 `--frozen` 執行，只做一個跨平台 bundle。`python` 類型不適合本專案。

---

## (a) `server.type = "uv"`

### manifest 版本與驗證器實際要求
- `src/schemas/0.3.ts` 的 `type: z.enum(["python", "node", "binary"])` 不含 `uv`；`src/schemas/0.4.ts` 是 `z.enum(["python", "node", "binary", "uv"])` [M3]。因此 `uv` 只能用 `"manifest_version": "0.4"`。`LATEST_MANIFEST_VERSION = "0.4"`，`DEFAULT_MANIFEST_VERSION = "0.3"`（`mcpb init` 預設產生 0.3）[M4]。
- 已發佈的 CLI `@anthropic-ai/mcpb@2.1.2`（npm 最新版，2025-12-04）的 0.4 schema 已含 `uv` [M3][P3]。
- 嚴格 schema 要求 `mcp_config` 必填（`mcp_config: McpbManifestMcpConfigSchema`，沒有 `.optional()`）[M3]，`entry_point` 也必填。MANIFEST.md 寫 `mcp_config` 可省略 [M1]，兩者矛盾。維護者在 #201 說 v0.4 對所有類型都要求 `mcp_config` [I7]；#263 與 PR #270 仍在要求改成選填，兩者都還沒合併 [I8]。結論：**一定要寫 `mcp_config`**。
- `mcpb validate`/`pack` 會檢查 `entry_point` 檔案存在（不存在是錯誤），副檔名不是 `.py` 時只給警告（`Expected: .py`）[M6]。所以 `entry_point` 要指向 bundle 內一個真的存在的 `.py` 檔，例如 `src/mymcps/image/server.py`；實際啟動方式由 `mcp_config` 決定。主機在有 `mcp_config` 時會不會使用 `entry_point`：**未能確認**。
- `compatibility` 是 strict object，只允許 `claude_desktop`、`platforms`、`runtimes.python`/`runtimes.node`；沒有 CPU 架構欄位 [M3][I5]。
- 驗證器**不會**檢查 `uv` bundle 裡有沒有 `server/lib`、`server/venv`（規格寫「Must NOT include」[M1]，但 `validate.ts` 沒有對應檢查 [M6]）。`pack` 的預設排除清單沒有 `.venv`、`uv.lock`、`__pycache__` [M7]，這些要自己寫進 `.mcpbignore`。

### 主機（Claude Desktop）在安裝與啟動時做什麼
- 規格只說相依「installed by the host application using UV」[M1]；範例 README 列出：下載對應平台的 Python、建立隔離 venv、依 `pyproject.toml` 安裝相依 [M5]。
- 官方範例的 `mcp_config` 是 `"command": "uv"`、`"args": ["run", "--directory", "${__dirname}", "src/server.py"]` [M5]；`file-manager-python` 範例也改成 `uv` 類型，同一形式，另外附加了參數與 `env` [M5]。
- uv 的取得：Claude Desktop 日誌顯示先找系統 uv，找不到就下載寫死的版本（當時是 0.9.7），下載來源是 `github.com/astral-sh/uv/releases`，並驗證 checksum；維護者確認系統上有 uv 時會優先使用 [I3]。這是 bug 回報裡的日誌與維護者說法，規格沒有寫。
- 主機是不是把 `mcp_config` 的 `command: "uv"` 換成自己下載的 uv 路徑後原樣執行：**未能確認**。間接證據：#217 回報者的 `mcp_config` 用了 `uv run --python 3.11 --with ...`，維護者分析時把問題歸到 env 合併 bug，沒有提到參數被忽略 [I6]（推論：主機會照 `args` 執行）。
- 2026-11-24 的 Claude Desktop 版本說明（General 節）：Python desktop extensions 的套件與下載的 Python 改放在 Claude 的資料夾，更新後會重新下載；連不到套件索引或 Python 下載來源的電腦可能「fail to install, reinstall or start」[A3]。由此可知：
  - **首次安裝與啟動需要網路**（PyPI 與 Python 下載來源；沒有系統 uv 時還要連 GitHub）[A3][I3]。
  - venv 與 Python 不放在 bundle 目錄，而放在 Claude 的資料夾 [A3]。確切路徑，以及主機是用 `UV_PROJECT_ENVIRONMENT`、`UV_CACHE_DIR` 還是別的方式做到：**未能確認**。
  - 「Python desktop extensions」是不是只指 `uv` 類型：版本說明沒寫，**未能確認**（推論：是，因為 `python` 類型不會下載 Python）。
- 安裝時會不會先跑一次 `uv sync`（還是要到第一次啟動時才由 `uv run` 同步）：**未能確認**。[A3] 的「install」字樣暗示安裝階段就會下載。
- 啟動逾時：一般版本的逾時說明，我只找到一條：2026-11-24 版修正了本機 MCP server 的工具呼叫在 60 秒後逾時的問題 [A3]。「首次執行下載套件時的啟動逾時預設改為 120 秒」那一條（`startupTimeoutSec`）在 3P 節，而且是針對 managed 的本機 server [A3]。一般安裝的 extension 第一次 `uv run` 要下載約 90 MB（見下方大小），會不會逾時：**未能確認**。

### 相依解析與釘版（本專案的 exact-pin 政策）
uv 本身的行為（[U*]）。前提是主機照我們的 `mcp_config` 執行 `uv run`：
- `uv run` 在專案目錄會自動 lock 與 sync [U1]。`uv.lock` 存在時，uv 優先使用鎖定的版本，只有 `pyproject.toml` 的限制排除了鎖定版本時才會改變 [U1]。
- `--locked`：lockfile 缺少或過期就報錯；`--frozen`：直接以 lockfile 為準、不檢查是否過期，lockfile 不存在就報錯 [U1][U4]。**建議在 `args` 加 `--frozen`**（推論）：版本完全由我們附的 `uv.lock` 決定，也不必在使用者機器上寫入 lockfile。
- `uv.lock` 是 universal（跨平台）lockfile，涵蓋各 OS、架構與 Python 版本 [U2]。這點比本 repo 的 `requirements.txt` 好：`requirements.txt` 在 Windows 產生，只在 macOS/Linux 需要的套件不會被釘住（CLAUDE.md 已記錄這個限制）。
- 另一種做法：在 bundle 的 `pyproject.toml` 寫 `[tool.uv] constraint-dependencies = [...]`，`uv run` 只會讀 workspace 根目錄 `pyproject.toml` 裡的這個設定 [U3]。內容可以直接放 `requirements.txt` 的各行（推論）。`uv run` 沒有 `--constraints` 參數（CLI 參考的 `uv run` 節找不到）[U4]。
- `--exclude-newer <日期>` 可作為額外保險 [U4][U6]。
- 官方 `file-manager-python` 範例的 `.mcpbignore` **排除了 `uv.lock`** [M5]，`hello-world-uv` 範例沒有 lockfile。官方沒有說明附上 lockfile 是否受支援，也沒有禁止。**主機會不會傳入自己的參數，或用環境變數（例如 `UV_FROZEN`、`UV_LOCKED`）覆寫我們的鎖定行為：未能確認。**
- 開發相依：uv 預設只同步 `dev` 這個 dependency group [U1]。本專案的 `dev` 是 `[project.optional-dependencies]` 的 extra，不是 group，所以預設不會被安裝（推論，依據是 [U1] 說 extras 預設不同步）。

### 能否安裝我們自己的套件、加 extras
- 在專案目錄執行 `uv run` 時，專案有 `[build-system]` 就會被 build 並以 editable 方式安裝進專案 venv [U1][U5]；`[project.scripts]` 的指令（例如 `mymcps-image`）可以用 `uv run mymcps-image` 執行 [U5]。所以最直接的做法是讓 bundle 根目錄就是本專案的一份精簡複本（`pyproject.toml`、`src/mymcps/`、`uv.lock`），`args` 寫 `["run", "--directory", "${__dirname}", "--frozen", "mymcps-image"]`（推論，沒有官方範例用 console script）。
- build 會在隔離環境中下載 build 相依（hatchling）[U5]，所以使用者端需要多一次下載（推論）。替代做法：bundle 內放預先 build 好的 `mymcps-*.whl`，用 `[tool.uv.sources]` 的 `path` 指向它（uv 支援 wheel 作為 path 來源 [U7]）。這需要另一份專供 bundle 用的 `pyproject.toml`（推論）。
- extras：`uv run --extra <名稱>` [U4]。image server 的 `image` extra 是空的，不需要；video/audio 用 `--extra video` 之類（推論）。
- 怎麼把 `user_config`（API key）傳進程序：用 `mcp_config.env`，寫 `${user_config.KEY}` [M1]。#291 回報 `uv` 類型的 env 沒有傳進程序，回報者後來自己留言說已在 Claude Desktop 修正 [I9]。#217 的 env 合併 bug 出在 mcpb 程式碼，`main` 已修正（目前 `src/shared/config.ts` 是合併 `platform_overrides` 的 env）[M8][I6]；含這個修正的 CLI 版本是否已隨 Claude Desktop 發佈：**未能確認**。

### Windows 相關
- 主機會依架構下載 uv（日誌出現 `win32-arm64`）[I3]。#203：Windows ARM64 上，因為寫死的 checksum 過期，所有 `uv` 類型 extension 都裝不起來；暫時解法是先自己裝 uv（`winget install astral-sh.uv`）。issue 已以「不屬於 mcpb CLI 範圍」關閉，Claude Desktop 是否已修正：**未能確認** [I3]。
- 本專案的相依在 Windows ARM64 沒有 wheel：`litellm==1.104.0` 只有 `win_amd64` 和其他平台的 wheel，`tiktoken==0.14.0` 沒有 `win_arm64` wheel [P1]。uv 遇到沒有對應 wheel 的情況會改從原始碼 build [U6]（推論：在 ARM64 Windows 上很可能失敗）。pillow 12.3.0、pydantic-core 2.50.0 有 `cp310` 的 `win_arm64` wheel [P1]。
- x64 Windows：所有被釘住的版本都有 `cp310`/`abi3` 的 `win_amd64` wheel（我逐一查過 `requirements.txt` 的 79 個套件）[P1]。
- 舊版 Claude Desktop 對 `python` 類型的 extension，若偵測不到系統 Python 就拒絕安裝（顯示不相容）[I10]；維護者說 `uv` 類型可避開這項檢查 [I10]。

### 建置步驟（`mcpb` CLI）
1. 準備 bundle 目錄（推論）：`manifest.json`、精簡的 `pyproject.toml`（或直接用本專案的）、`uv.lock`（`uv lock` 產生）、`src/mymcps/`、`icon.png`、`.mcpbignore`（列出 `.venv/`、`__pycache__/`、`*.pyc`、`tests/`、`.scratch/` 等）[M5][M7]。
2. `manifest.json`：`"manifest_version": "0.4"`；`server.type: "uv"`；`entry_point` 指向一個存在的 `.py` 檔；`mcp_config.command: "uv"`；`args` 用 `run --directory ${__dirname} --frozen mymcps-image`；`env` 以 `${user_config.*}` 傳 key 或 `MYMCPS_CONFIG`；`compatibility.platforms: ["win32"]`（之後加 `darwin`），`runtimes.python: ">=3.10"` [M1][M3][M5]。
3. `npm install -g @anthropic-ai/mcpb`，接著 `mcpb validate <dir>`、`mcpb pack <dir> mymcps-image.mcpb` [M2]。
4. 選用：`mcpb sign`（已知問題：#278 回報簽章後的檔案會被嚴格的 zip parser 拒絕，Claude Desktop 也在其中，該 issue 仍開著 [I11]）。
5. 在沒有安裝 Python 與 uv 的乾淨 Windows 上用 Settings > Extensions 拖入安裝，再實測 [A2]。

### 風險
- 依賴網路與第三方來源（PyPI、Python 與 uv 的下載來源）；更新 Claude Desktop 後會重新下載 [A3]。
- 主機用的 uv 版本固定（曾是 0.9.7）[I3]；我們的 `uv.lock` 要能被那個版本讀取（推論）。uv 有 lockfile 版本機制，新版 uv 產生的 lockfile 舊版不一定讀得了 [U6]，所以要用不高於主機版本的 uv 來產生 lock（推論；主機目前用的 uv 版本：**未能確認**）。
- 規格與 schema 互相矛盾（`mcp_config`），`uv` 類型才剛脫離 experimental [I7][I12]。
- Windows ARM64：已知安裝失敗 [I3]，而且缺 wheel [P1]。
- stdout 是 MCP 傳輸通道：`uv run` 的同步訊息會不會寫到 stdout：**未能確認**（推論：uv 的進度訊息走 stderr，需要實測）。

### 未能確認（uv）
主機是否原樣執行我們的 `args`；是否尊重 `--frozen` 與 bundle 內的 `uv.lock`；主機目前用的 uv 版本；venv/cache 的實際位置；安裝階段與第一次啟動各做什麼；一般安裝 extension 的啟動逾時；`entry_point` 在有 `mcp_config` 時的作用；離線行為。

---

## (b) `server.type = "python"`

### 相依如何打包
- 規格：所有相依都要打包進 bundle，可放 `server/lib`（套件）或 `server/venv`（完整 venv）；Python 版本寫在 `compatibility.runtimes.python` [M1]。範例 `mcp_config` 是 `"command": "python"`，並設 `"PYTHONPATH": "${__dirname}/server/lib"` [M1]；`mcpb init` 選 Python 時也產生同樣的設定 [M9]。
- `server/venv` 不可行：Python 文件說 venv「Not considered as movable or copyable」[Py2]；維護者也承認 venv 不可攜（symlink、絕對路徑的 shebang、平台專用的原生模組）[I2]。
- `server/lib` 搭配 `PYTHONPATH`：`.pth` 檔只會在 site 目錄被處理 [Py1]，`PYTHONPATH` 指到的目錄不算 site 目錄（推論，依據是 [Py1] 的定義）。本專案的 `pywin32` 靠 `pywin32.pth` 加路徑（本機 `.venv` 中可見）。它只被 `mcp/os/win32/utilities.py`（client 端程序管理）引用，server 端可能用不到（推論）。替代做法：在入口檔裡呼叫 `site.addsitedir()`（推論）。
- 官方的 Python 範例 `file-manager-python` 已在 PR #206 改成 `uv` 類型 [I12]。目前**沒有任何官方的 `python` 類型範例**（examples 目錄只有 `hello-world-uv` 與 `file-manager-python` 兩個 Python 範例，兩者都是 `uv`）[M5]。

### 用哪個 Python
- Claude Desktop 內建 Node.js，不內建 Python [A1][A2]；Anthropic 的 MCPB 建置文件也只說 Node.js「Included with Claude Desktop」[A2]。
- 所以 `command: "python"` 會用使用者 PATH 上的 Python。macOS 上只有 `python3` 時出現 `spawn python ENOENT` [I13]。舊版 Claude Desktop 偵測不到系統 Python 時會拒絕安裝 [I10]。主機怎麼拿 `runtimes.python` 和使用者的 Python 比對：**未能確認**。
- 在 Windows 上，`python` 可能解析到 Microsoft Store 的別名 stub：**未能確認**（推論，需要實測）。

### 為什麼編譯相依讓它不可攜
- README：「Cannot portably bundle compiled dependencies (e.g., pydantic…)」[M2]。維護者 joan-anthropic 說，pydantic 要求使用者機器上的 Python 版本和 build bundle 時的完全一樣 [I1]。
- 本專案（`requirements.txt` 的版本，Windows x64）[P1]：
  - 綁定 CPython 小版本（`cp310-cp310`）：`pydantic-core`、`pillow`、`tiktoken`、`pywin32`（以及 `jiter`、`regex`、`rpds-py`、`multidict`、`yarl`、`frozenlist`、`propcache`、`aiohttp` 等；最後這幾個是推論，我沒有逐一列出檔名）。
  - `abi3`（3.10 以上都能用，但仍綁 OS 與架構）：`litellm`（1.104.0 有編譯 wheel，**本身就不是純 Python**）、`tokenizers`、`hf-xet`。
  - 推論：在 Windows x64 + Python 3.10 build 的 `server/lib`，只能在 Windows x64 + Python 3.10.x 上運作。使用者裝的是 3.11 或 3.12 就會 import 失敗。

### 每個平台各做一個 bundle 是否是被認可的做法
- `compatibility.platforms` 可限定 `darwin`/`win32`/`linux` [M1]。維護者在 #93 說，相依和平台有關時要在 `compatibility.platforms` 宣告，並承認每個平台各發一份「non-ideal」[I4]。在 #10 也把「每個 platform/arch 各一個 MCPB，`compatibility.platforms` 縮到單一平台」列為兩種模式之一 [I5]。
- 但 schema 沒有 CPU 架構欄位（0.1 到 0.4 都沒有），維護者稱這是「genuine gap」[I5]。Python 小版本也無法用 platforms 表達，只能靠 `runtimes.python`，而主機怎麼執行這項比對沒有文件說明（**未能確認**）。
- 推論：這個模式「有被提過」，但對 Python 來說保證不了能跑起來；維護者對 Python 的回答已一律導向 `uv` [I2][I4][I5][I10][I13]。

### 大小
- 以 `requirements.txt` 的版本計，`win_amd64`/`cp310` wheel 壓縮後合計約 121 MB（79 個套件；含 `imageio-ffmpeg` 31 MB，image server 不需要它）。最大的是 `litellm` 37.6 MB、`botocore` 16 MB、`pillow` 7.2 MB、`pywin32` 6.9 MB [P1]。image server 推估約 90 MB 壓縮、解壓後數百 MB（推論；本機 `.venv` 裡光 `litellm` 就佔 149 MB，dev 相依也在同一個目錄）。
- 對照：`uv` bundle 只有原始碼加 lockfile，官方說約 2 KB 到 100 KB [M1][M5]，但使用者端首次仍要下載同樣這麼多的 wheel（推論）。

### 建置步驟（如果還是要做）
1. 用與目標使用者相同的 Python 小版本與架構：`pip install -c requirements.txt --target bundle/server/lib .`（推論；這不是 mcpb 文件的指令）。
2. `manifest.json`：`"manifest_version": "0.3"` 或 `"0.4"`，`server.type: "python"`，`entry_point: "server/main.py"`，`mcp_config: {"command": "python", "args": ["${__dirname}/server/main.py"], "env": {"PYTHONPATH": "${__dirname}/server/lib"}}`，`compatibility.platforms: ["win32"]`，`runtimes.python` 寫成同一個小版本 [M1]。
3. `mcpb validate`、`mcpb pack` [M2]。macOS 要在 macOS 上另外 build 一份 bundle。

### 風險
需要使用者自備特定小版本的 Python；`python` 指令可能解析錯誤或不存在 [I13][I10]；bundle 很大；`.pth` 不會被處理；每多支援一個 OS/架構/Python 版本就要多做一個 bundle；官方已不再示範這種類型 [M5][I12]。

### 未能確認（python）
主機怎麼比對 `runtimes.python`；Windows 上 `python` 的解析順序；主機是否限制 bundle 大小。

---

## 比較表

| 項目 | `uv` | `python` |
|---|---|---|
| manifest_version | 必須 `0.4` [M3] | `0.3` 或 `0.4` [M3] |
| `mcp_config` | 實際必填（schema）[M3][I7] | 必填 [M3] |
| 使用者要自備 | 無（Claude Desktop 會下載 uv 與 Python）[I3][A3] | 相同小版本的 Python [A1][I1] |
| 首次網路 | 必要（install/reinstall/start）[A3] | 不需要（推論） |
| 釘版 | `uv.lock` + `--frozen` 或 `constraint-dependencies`（uv 行為；主機是否尊重：未能確認）[U1][U3] | build 時以 `-c requirements.txt` 固定，內容固定在 bundle 內（推論） |
| 跨平台 | 一個 bundle；Win ARM64 有已知問題 [I3][P1] | 每個 OS×架構×Python 小版本一個 bundle [I4][I5] |
| 大小 | KB 級 [M1] | 約 90–120 MB 壓縮 [P1] |
| 官方態度 | 推薦的 Python 做法 [I2][I12] | 已無官方範例 [M5] |

## 建議（推論）

對本專案的 image server，採用 **`uv` 類型**：
1. 只有它能讓一個 bundle 同時支援 Windows x64 與之後的 macOS；`python` 類型要同時綁 OS、架構與 Python 小版本，而本專案連 `litellm` 都是編譯套件 [P1]。
2. exact-pin 政策可以用 bundle 內附的 universal `uv.lock` 加 `--frozen` 來維持，而且對 macOS 的釘版比目前在 Windows 產生的 `requirements.txt` 更完整 [U2]。LiteLLM 的 `==1.104.0` 已寫在 `pyproject.toml` 的 `dependencies`，即使 lockfile 被忽略也還在（推論）。
3. 代價是首次需要網路，以及依賴主機的 uv 版本。要用 `compatibility.platforms: ["win32"]` 起步，並在 README 註明 Windows ARM64 不支援（或要先自行安裝 uv）。
4. 動手前要實測（決定性的未知數）：主機是否原樣執行 `uv run --directory ${__dirname} --frozen mymcps-image`；`uv.lock` 的版本相容性；首次啟動的逾時；stdout 是否乾淨；`user_config` → `env` 是否傳得進去。這些可以寫成 `docs/manual-testing/` 的檢查項目。

---

## Sources

- [M1] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/MANIFEST.md
- [M2] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/README.md ；https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/CLI.md
- [M3] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/schemas/0.4.ts ；…/main/src/schemas/0.3.ts ；https://raw.githubusercontent.com/modelcontextprotocol/mcpb/v2.1.2/src/schemas/0.4.ts
- [M4] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/shared/constants.ts ；…/src/shared/manifestVersionResolve.ts
- [M5] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/ （`manifest.json`、`pyproject.toml`、`README.md`、`.mcpbignore`）；…/examples/file-manager-python/ （`manifest.json`、`pyproject.toml`、`.mcpbignore`）；repo tree：https://api.github.com/repos/modelcontextprotocol/mcpb/git/trees/main?recursive=1
- [M6] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/node/validate.ts
- [M7] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/node/files.ts
- [M8] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/shared/config.ts
- [M9] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/src/cli/init.ts
- [I1] https://github.com/modelcontextprotocol/mcpb/pull/158 （含 joan-anthropic 2025-11-26 留言）
- [I2] https://github.com/modelcontextprotocol/mcpb/issues/9 （bryan-anthropic 2026-03-13）
- [I3] https://github.com/modelcontextprotocol/mcpb/issues/203
- [I4] https://github.com/modelcontextprotocol/mcpb/issues/93 （joan-anthropic 2025-08-29）；https://github.com/modelcontextprotocol/mcpb/issues/17
- [I5] https://github.com/modelcontextprotocol/mcpb/issues/10 （bryan-anthropic 2026-03-13）
- [I6] https://github.com/modelcontextprotocol/mcpb/issues/217
- [I7] https://github.com/modelcontextprotocol/mcpb/issues/201 ；https://github.com/modelcontextprotocol/mcpb/pull/173
- [I8] https://github.com/modelcontextprotocol/mcpb/issues/263 ；https://github.com/modelcontextprotocol/mcpb/pull/270 ；https://github.com/modelcontextprotocol/mcpb/pull/181
- [I9] https://github.com/modelcontextprotocol/mcpb/issues/291
- [I10] https://github.com/modelcontextprotocol/mcpb/issues/84 ；https://github.com/modelcontextprotocol/mcpb/issues/96
- [I11] https://github.com/modelcontextprotocol/mcpb/issues/278 （只看了標題）
- [I12] https://github.com/modelcontextprotocol/mcpb/pull/206
- [I13] https://github.com/modelcontextprotocol/mcpb/issues/64
- [U1] https://raw.githubusercontent.com/astral-sh/uv/main/docs/concepts/projects/sync.md
- [U2] https://raw.githubusercontent.com/astral-sh/uv/main/docs/concepts/projects/layout.md
- [U3] https://docs.astral.sh/uv/reference/settings/ （`constraint-dependencies`）
- [U4] https://docs.astral.sh/uv/reference/cli/ （`uv run` 節：`--frozen`、`--locked`、`--directory`、`--extra`、`--offline`、`--exclude-newer`）
- [U5] https://raw.githubusercontent.com/astral-sh/uv/main/docs/concepts/projects/config.md ；…/docs/concepts/projects/run.md
- [U6] https://raw.githubusercontent.com/astral-sh/uv/main/docs/concepts/resolution.md
- [U7] https://raw.githubusercontent.com/astral-sh/uv/main/docs/concepts/projects/dependencies.md
- [A1] https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop
- [A2] https://claude.com/docs/connectors/building/mcpb.md ；https://claude.com/docs/connectors/custom/desktop-extensions.md
- [A3] https://claude.com/docs/cowork/changelog.md （Claude Desktop 版本說明：v7.37095.0 2026-11-24 的 General 節；3P 節的 v1.19367.0 與 v1.15200.0 只適用第三方部署）
- [P1] https://pypi.org/pypi/<套件>/<版本>/json （逐一查 `requirements.txt` 的套件；重點：litellm/1.104.0、pillow/12.3.0、pydantic-core/2.50.0、tiktoken/0.14.0）
- [P3] `npm view @anthropic-ai/mcpb versions time`；https://api.github.com/repos/modelcontextprotocol/mcpb/releases
- [Py1] https://raw.githubusercontent.com/python/cpython/3.10/Doc/library/site.rst
- [Py2] https://raw.githubusercontent.com/python/cpython/3.12/Doc/library/venv.rst
