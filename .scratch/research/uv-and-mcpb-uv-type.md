# 研究筆記：uv / uvx 與 MCPB `uv` server 類型

> 查證日期：2026-11-30。只用一手來源（docs.astral.sh、astral-sh/uv、modelcontextprotocol/mcpb 的原始檔與 issue/PR、PyPI JSON、Anthropic 支援文件）。
> 取得方式標記：
> - 【原文】用 `curl` 取得 GitHub raw 檔或 API JSON，內容逐字，可信度最高。
> - 【摘要】用 WebFetch 取得，工具會先由小模型摘要，並非逐字轉錄，視為「未逐字驗證」。
> - 標「未能確認」表示一手來源沒有寫，或我沒取得到。
> 前置筆記：`.scratch/research/mcpb.md`（本篇補足其中「uv 類型」未能確認的部分）。

## 簡短回答

`uvx --from 'mymcps[all]' mymcps-video` 是文件有範例的形式（`--from` 加 extras，再接可執行檔名），環境會暫存在 uv cache，首次執行需要網路 [U1][U2]。`uv tool run` 與 `uv tool install` 都有 `--constraints`/`-c`（環境變數 `UV_CONSTRAINT`）、`--exclude-newer`、`--offline` 選項 [U4]，但文件沒有說 `uvx` 會讀專案的 `uv.lock`，且 `uv tool` 指令只讀使用者/系統層級設定檔、忽略目前目錄的 `uv.toml`/`pyproject.toml` [U6]。因此「只有一行指令的 MCP 註冊」若要維持 requirements.txt 的完整釘版，需把 `-c <檔案>` 或 `UV_CONSTRAINT` 放進註冊的 args/env（可行性取決於用戶端能否設 env，此點 uv 文件沒寫）。MCPB 的 `uv` 類型需要 `manifest_version` `0.4`、`pyproject.toml`、`server.type = "uv"`、`entry_point`；官方範例同時寫了 `mcp_config`（`uv run --directory ${__dirname} ...`）[M1][M2]。Claude Desktop 找不到系統 uv 時會自己下載 uv（issue 日誌佐證，非規格明文），官方只明說支援 Claude macOS 與 Windows，其他用戶端與 Linux 未能確認 [M3][M4]。

---

## 1. `uvx` / `uv tool run` 的指令形式、快取與首次網路

### 指令形式
- `uvx` 是 `uv tool run` 的別名 [U1]（【原文】`docs/guides/tools.md` 與【摘要】CLI 參考一致）。
- 套件名與可執行檔名不同時用 `--from`：`uvx --from httpie http` [U1]（【摘要】；該頁 raw 原文已用 grep 看到 `--from` 範例行）。
- extras，原文範例（【原文】）：`uvx --from 'mypy[faster-cache,reports]' mypy --xml-report mypy_report`；加版本：`uvx --from 'mypy[faster-cache,reports]==1.13.0' mypy ...` [U1]。
- 套用到本專案（由文件範例類推，不是文件逐字）：
  - PyPI：`uvx --from 'mymcps[all]' mymcps-video`。
  - 只裝一個 extra：`uvx --from 'mymcps[video]' mymcps-video`。
  - 釘版本：`uvx --from 'mymcps[all]==<版本>' mymcps-video`（`@<版本>` 簡寫只接受精確版本且是對「指令名 = 套件名」的情形 [U1]，所以本專案要用 `--from`）。
- git 來源（【原文】）：`uvx --from git+https://github.com/httpie/cli httpie`；指定分支、tag 或 commit 以 `@` 接在 URL 後，如 `...cli@3.2.4`、`...cli@2843b87` [U1]。
- **git 來源再加 extras 的寫法：文件頁未給範例，未能確認。**（PEP 508 的 `'mymcps[all] @ git+https://...'` 我沒有在 uv 文件中找到，勿當作已驗證。）
- `uv tool install` 版本（持久安裝、會把套件所有可執行檔裝到 PATH）：`uv tool install httpie`、`uv tool install git+https://github.com/httpie/cli` [U1]。
- 另有 `--with <pkg>` 加額外套件 [U1]。

### Windows
- 文件頁中唯一的 Windows 專屬內容是舊式 setuptools scripts（`.ps1`/`.cmd`/`.bat` 副檔名搜尋）[U1]（【摘要】）。本專案是 `console_scripts` 入口，文件未說明 Windows 上有任何不同寫法；我沒有找到 Windows 專屬的 `uvx --from 'pkg[extra]'` 說明。
- PowerShell 引號：文件範例使用單引號 `'...'`（shell 範例為 POSIX 風格）；PowerShell 下單引號亦屬字面字串，這是 PowerShell 行為而非 uv 文件內容，**未由 uv 文件驗證**。
- 安裝 uv 的 Windows 指令（【摘要】）[U7]：`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`、`winget install --id=astral-sh.uv -e`、`scoop install main/uv`；亦可 `pip install uv`。

### 快取與首次成本
- `uvx` 的環境存在 uv cache，視為可丟棄：「`uv cache clean` 會刪除它」；環境只是為了降低重複呼叫的負擔 [U2]（【原文】`docs/concepts/tools.md` 第 33–35 行）。
- 首次呼叫用「最新可用版本」，之後沿用快取版本，除非要求不同版本、cache 被清除或刷新 [U2]（【原文】第 50–52 行）。用 `@latest` 強制刷新。
- `uv tool install` 的環境持久，除非解除安裝不會被移除 [U2]（【摘要】）。
- 首次需要網路的明文：文件沒有直接寫「首次需要網路」；`--offline` 的描述是「只用本機快取資料與檔案」[U4]（【摘要】）。由此推論：快取已存在時可離線，首次（無快取）需要網路下載套件與 Python（推論）。
- 首次的時間成本（秒數）：一手來源沒有數字，**未能確認**。以本專案計，`imageio-ffmpeg` 輪子 0.8.2 約 20–68 MB（依平台）、Pillow 另計 [P1]，下載量偏大（PyPI 檔案大小，【原文】）。

---

## 2. 釘版（pinning）

### 選項與環境變數（【摘要】CLI 參考，已確認這些選項出現在 `uv tool run` 與 `uv tool install` 兩節）[U4]
| 選項 | 環境變數 | 說明（摘要） |
|---|---|---|
| `--constraints` / `-c` | `UV_CONSTRAINT` | 以 requirements 檔限制版本；`uv tool install` 的說明：constraints 只控制版本、不觸發安裝 |
| `--overrides` | `UV_OVERRIDE` | 覆寫相依套件的需求 |
| `--exclude-newer` | `UV_EXCLUDE_NEWER` | 只考慮在指定時間前上傳的檔案；接受 RFC 3339 時間戳、本地日期、`24 hours`/`1 week`/`30 days`、ISO 8601 期間（如 `P7D`）；`false` 可停用 |
| `--offline` | `UV_OFFLINE` | 停用網路，只用快取 |
| `--with-requirements` | 無 | 以檔案內的套件執行（requirements.txt、PEP 723、`pylock.toml`）；注意是「加入套件」而不是「限制版本」 |
| `--python` / `-p` | `UV_PYTHON` | 指定 Python |

- 「constraints 只對已被直接或間接拉進來的套件生效」[U8]（【摘要】`concepts/resolution`）。這與 pip 的 `-c` 語意相同。
- `UV_CONSTRAINT` 對 build 相依不生效；build 相依要用 `--build-constraint`/`UV_BUILD_CONSTRAINT` [U9]（【摘要】）。
- 環境變數頁對每個變數是否套用在 `uv tool`/`uvx` 沒有說明 [U10]（【摘要】，該頁列出 `UV_CONSTRAINT`、`UV_OVERRIDE`、`UV_EXCLUDE_NEWER` 等，皆「Not stated」）。但 CLI 參考把它們列為 `uv tool run`/`uv tool install` 選項的環境變數，可合理推論有效；**實測前視為未驗證**。
- `--exclude-newer` 的相對期間（`1 week` 等）是在新版文件才有（【摘要】）；本專案若要用，需確認所用 uv 版本支援（目前最新 0.13.10，見第 6 節）。

### `uvx` 是否使用專案 `uv.lock`
- 概念頁說 `uv tool run <name>` 幾乎等同 `uv run --no-project --with <name> -- <name>` [U2]（【摘要】）。`--no-project` 表示不使用目前專案。我**沒有找到任何文件陳述 `uvx` 會讀取 `uv.lock`**；「`uvx --from <套件>` 會用該套件發佈包內的鎖定檔」更是沒有文件支持，**未能確認**，且 PyPI 套件本身不帶 `uv.lock`（推論）。
- 設定檔：`uv tool` 指令忽略本機（目前目錄與上層）設定檔，只讀使用者層級（Windows：`%APPDATA%\uv\uv.toml`）與系統層級（`%PROGRAMDATA%\uv\uv.toml`）[U6]（【摘要】；該頁沒有特別點名 `uvx`）。所以把 constraints 寫在專案的 `[tool.uv]` 對 `uvx` 無效；寫在使用者層級 `uv.toml` 的 `constraint-dependencies` 是否可行，**未能確認**。

### 讓傳遞相依保持釘住的可用手段（皆來自上表或 uv 文件）
1. `uvx -c requirements.txt --from 'mymcps[all]==<版本>' mymcps-video`（`-c` 在 `uv tool run` 選項中，【摘要】[U4]）；`uv tool install -c requirements.txt 'mymcps[all]==<版本>'` 亦同。本專案 `requirements.txt` 是 pip-compile 產物，格式 uv 的 `--constraints` 可讀（uv 文件稱 constraints 檔為 requirements 格式 [U9]【摘要】）。本專案的檔內若含 `-e .` 或 hashes 時行為：**未能確認**。
2. `UV_CONSTRAINT=<路徑>` 環境變數同效 [U4][U10]。
3. `uv export --format requirements.txt --output-file requirements.txt`：由 `uv.lock` 匯出 [U11]（【摘要】）。是否含 hash、`--no-emit-project` 等旗標：該頁沒寫，要看 CLI 參考的 `uv export`，我**未取得**，未能確認。
4. `--exclude-newer`：只能限制「日期」，不是逐套件釘版；不能取代 constraints 檔，但可作為額外保險（推論）。
5. 加 `--offline` 搭配已暫存環境：可避免執行期再向網路取包（推論自 [U4] 的描述）。

### 在「只給一行指令」的 MCP 註冊裡哪些可行
- 一行指令內可直接寫的：`--from 'mymcps[all]==X'`、`-c <絕對路徑>`、`--exclude-newer <值>`、`--python 3.12`、`--offline`（都是命令列選項 [U4]）。
- 需要 env 才能設的（`UV_CONSTRAINT` 等）：取決於用戶端註冊格式是否支援 `env` 欄位。MCP 官方「連接本機 server」頁使用 `command`/`args`/`env`（Claude Desktop 的 `claude_desktop_config.json`）——此點我在前一份筆記中引用過 [S6 of mcpb.md]，本次未重取，不再逐字驗證。
- `-c` 的路徑必須是用戶端機器上存在的絕對檔案；MCP 註冊一行指令無法內嵌檔案內容，也無法使用遠端 URL 的證據：uv 文件說 requirements 檔可為檔案，**對 URL 是否可行未能確認**。

---

## 3. Python 版本

- 搜尋順序（【摘要】）[U3]：`UV_PYTHON_INSTALL_DIR` 下的 uv 管理安裝 → PATH 上的 `python`/`python3`/`python3.x`（Windows：`python.exe`，另含登錄檔與 Microsoft Store 直譯器）→ 若都不符合，檢查是否有可下載的受管版本。
- 自動下載：預設 `python-downloads = automatic`，找不到時自動下載（【原文】`concepts/python-versions.md` 第 55、374–384 行：預設 automatic、`manual` 僅允許 `uv python install` 時下載、`--no-python-downloads` 對單次指令停用）[U3]。環境變數 `UV_PYTHON_DOWNLOADS` 對應該設定 [U10]（【摘要】）。
- 可下載的版本清單隨每個 uv 版本凍結，要新版 Python 可能得升級 uv [U3]（【摘要】）。
- 工具環境的 Python：每個工具環境綁一個 Python；選擇邏輯與其他 venv 相同，但「忽略 `.python-version` 與 `pyproject.toml` 的 `requires-python` 這類非全域請求」[U2]（【摘要】）。`--python 3.10` 在 `uvx`/`uv tool install` 皆可 [U1]。
- **「套件自己的 `Requires-Python` 中繼資料是否使 `uvx` 自動挑滿足 `>=3.10` 的直譯器」：文件沒有明說，未能確認**（只能確定它不看專案的 `requires-python`）。保險作法是在註冊指令明寫 `--python 3.11` 之類（仍屬推論）。
- 網路：下載受管 Python 需要網路 [U3]（【摘要】）；離線行為：Python 頁**沒有**說明離線模式，只說可設 `manual`/`--no-python-downloads` 避免下載，是否能完全離線取決於已有可用 Python，頁面也沒有保證 [U3]。`--offline` 見第 2 節 [U4]。

---

## 4. MCPB `uv` server 類型

### manifest 要求（【原文】`MANIFEST.md`）[M1]
- 規格頭：`Current version: 0.3`、`Last updated: 2025-12-02`；但 uv 段落標「UV Runtime (v0.4+)」且範例 `"manifest_version": "0.4"`。文件內版本表述不一致，`manifest_version` 有效值全集在 MANIFEST.md 沒列，**未能確認**。
- uv 類型的規定（逐字摘錄短語）：「Must include `pyproject.toml` with dependencies」「Must NOT include `server/lib/` or `server/venv/`」「`mcp_config` is optional (host manages execution)」。
- 範例（【原文】）：
  ```json
  {"manifest_version": "0.4", "server": {"type": "uv", "entry_point": "src/server.py"}}
  ```
  這只是片段；通用必填欄位（`name`、`version`、`description`、`author.name`、`server`）仍適用（見前一份筆記）。
- 官方範例 `examples/hello-world-uv/manifest.json`（【原文】）[M2]：`manifest_version "0.4"`；`server.type "uv"`、`entry_point "src/server.py"`，且**有** `mcp_config`：`"command": "uv"`、`"args": ["run", "--directory", "${__dirname}", "src/server.py"]`；`compatibility`：`platforms ["darwin","linux","win32"]`、`runtimes.python ">=3.10"`。`pyproject.toml`（【原文】）：`requires-python = ">=3.10"`，`dependencies = ["mcp>=1.0.0"]`。
- 矛盾：PR #206（已於 2026-04-05 合併）說該範例原本少了 `mcp_config`，「causing `mcpb pack` to fail」，因此補上必填的 `mcp_config`（【摘要】）[M5]。亦即 MANIFEST.md 寫「optional」，但 `mcpb pack` 當時的驗證要求有 `mcp_config`。**目前 `main` 的行為未實測，未能確認**；穩妥做法是照範例寫 `mcp_config`。
- PR #158 加入 `uv` 類型時標為 experimental，PR #206 把 experimental 標籤移除（【摘要】）[M5][M6]。

### 主機如何執行
- 規格文字：相依「installed by the host application using UV」【原文】[M1]；README：「Host application manages Python and dependencies automatically」【原文】[M7]。具體啟動指令規格沒給；範例以 `mcp_config` 的 `uv run --directory ${__dirname} ...` 執行 [M2]。
- 本專案的啟動入口是 console script（`mymcps-video`）而非單一 `.py`。`uv run --directory ${__dirname} mymcps-video` 這種寫法（讓 bundle 內 `pyproject.toml` 依賴 `mymcps[video]`）**沒有官方範例，未能確認**；`entry_point` 欄位是否可為非檔案值，也**未能確認**。

### 使用者要不要先裝 uv？主機會不會下載？
- 規格/README/範例 README **沒有明說** [M1][M7][M3a]（範例 README【摘要】稱「without user setup」，並說 Claude Desktop 會「下載對應 Python、建立隔離虛擬環境」，但未說 uv 本身來源）。
- issue #203（【原文】GitHub API，非規格但為一手 bug 報告，含日誌）：Claude Desktop 的日誌顯示「System UV not found, downloading bundled version... Downloading UV 0.9.7 for win32-arm64」，從 `github.com/astral-sh/uv/releases/download/...` 下載並做 checksum 驗證；維護者回覆：「Claude Desktop uses a system UV installation when one is available」，且可用 `winget install astral-sh.uv` 當暫行解法 [M3]。結論：**主機優先用系統 uv，找不到時自行下載 uv（版本寫死，當時為 0.9.7），首次安裝需要連到 GitHub**。這是一個發生在 2026-03 的 Windows ARM64 checksum 不符問題，已於 2026-03-12 關閉為「超出 mcpb CLI 範圍」，是否已在 Claude Desktop 修正：**未能確認**。
- issue #84（【摘要】）：沒有系統 Python 時 Claude Desktop 曾拒絕安裝 Python 類型套件；維護者建議改用 `uv` 類型（2026-03-12 說 MCPB v0.4 加了 uv 類型）[M4a]。

### 首次啟動的網路需求
- 規格與 README 沒有說明（**未能確認**）；從上述日誌與 uv 行為推論：下載 uv（若系統無）、下載 Python（若無）、下載相依套件，皆需網路（推論）。

### venv 快取位置
- 一手來源**沒有說明**（範例 README 只說「isolated virtual environment」）**未能確認**。Windows 日誌在 `%APPDATA%/Claude/logs/main.log` [M3]，但那是日誌位置，不是 venv 位置。

### `user_config` 如何傳到程序
- 規格通則（【原文】）：值經 `${user_config.KEY}` 在 `mcp_config` 的 `args` 或 `env` 中替換；「Environment variables are ideal for sensitive data」[M1]。例：`"env": {"API_KEY": "${user_config.api_key}"}`。
- 因此 uv 類型要有 `mcp_config.env` 才有明文途徑傳入；`mcp_config` 省略時如何傳：規格**未說明**（**未能確認**）。
- issue #291（【摘要/部分原文】）：有人回報 Claude Desktop 對 uv 類型沒有把環境變數傳給 server，後來作者留言「This has been fixed in Claude Desktop」並結案（2026-07-23）；沒有維護者確認，也沒寫修正的版本 [M8]。

### 支援的用戶端
- README（【原文】）：Claude for macOS and Windows 使用此程式碼，並希望其他桌面 AI 應用程式採用 [M7]。README 未提 Linux。其他用戶端支援 uv 類型：**未能確認**。
- Anthropic 支援文件（【摘要】）：支援 Node.js、Python、binary 擴充；Node.js 內建於 Claude Desktop，不需使用者安裝；文件沒有提到 uv，也沒有列出支援的 OS [A1]。

---

## 5. 二進位 wheel / 內附二進位的已知問題與限制

- 規格聲稱 uv 類型「Handles compiled dependencies (pydantic, numpy, etc.)」，而傳統 python bundle 無法可攜地打包編譯相依 [M1][M7]（【原文】）。這是官方的動機，但沒有針對 Pillow 或 imageio-ffmpeg 的說明。
- PyPI JSON（【原文】）[P1]：
  - `imageio-ffmpeg` 0.8.2：僅有各平台 wheel（`py3-none-` 標籤，含 `win_amd64`、`win32`、`win_arm64`、macOS x86_64/arm64、manylinux_2_28 x86_64/aarch64），大小約 19–68 MB，另有 sdist（約 28 KB）。`requires_python >=3.10`。因 wheel 標籤是 `py3-none`，與 Python 版本無關；沒有對應平台 wheel 時才會落到 sdist，而 sdist 不含 ffmpeg 二進位（推論自檔案大小）。本專案 `requirements.txt` 目前釘 `imageio-ffmpeg==0.6.0`、`pillow==12.3.0`（【原文】本 repo）；我只查了最新版的檔案清單，未查這兩個釘住版本的 wheel 清單，**未能確認**它們在 `win_arm64` 有 wheel。
  - Pillow 最新 13.0.0 `requires_python >=3.11`，並有 Windows 的 `win32`/`win_amd64`/`win_arm64` wheel（cp311 起）；本專案釘的 12.3.0 我未查其 `requires_python`，**未能確認**是否支援 3.10，這影響 `requires-python >=3.10` 時在 3.10 的行為。
- uv 文件與 mcpb repo 中，我**沒有找到**任何針對 Pillow 或 imageio-ffmpeg 的已知問題或限制。GitHub issue 搜尋（【原文】API）：`imageio-ffmpeg` 在 `astral-sh/uv` 的結果只是關鍵字巧合；`mcpb` 的 `pillow` 搜尋無結果。
- 與 uv 類型相關、被記錄的 Windows 問題：mcpb issue #203（Windows ARM64 的 uv 下載 checksum 不符）[M3]，與二進位 wheel 無關，但屬於「Windows 上 uv 類型首次安裝」的實際失敗。
- 其他可能的風險（只是推論，沒有來源）：wheel 內附 ffmpeg 的可執行權限與防毒軟體掃描、uv link mode 差異。**未能確認**，需實測。
- uv 的 issue #9864（【原文】）：`uv tool install` 在安裝帶 extra 與不帶 extra 時解析到不同版本（舊 issue，已關閉）[U12]。提醒 extras 會讓解析結果不同，釘版應連同 extras 一起考慮；修正狀態我沒有逐字讀完，只見標題與使用者描述。

---

## 6. 版本與查證日期

- 查證日期：**2026-11-30**。
- uv：最新 GitHub release `0.13.10`，發佈於 `2026-11-24T21:15:44Z`（【原文】GitHub API）[U13]；安裝頁範例 URL 同為 `0.13.10`（【摘要】）[U7]。
- mcpb：最新 GitHub release `v2.1.2`，發佈於 `2025-12-04T04:49:44Z`（【原文】）[M9]；`package.json` 版本 `2.1.2`（【原文】）；`main` 分支最後 commit 日期約 2026-04-22（【原文】commits API 前 3 筆）。
- MCPB 規格：`MANIFEST.md` 頭 `0.3`、更新日 `2025-12-02`（【原文】），uv 類型使用 manifest `0.4`（【原文】）。release v2.1.2 是否已含 0.4 schema：**未能確認**（PR #206 於 2026-04-05 合併，晚於 release 發佈日 2025-12-04，故 `main` 與 release 可能不同；推論）。
- 我沒有查證 Claude Desktop 目前的版本號或哪個版本開始支援 uv 類型。

---

## 資料取得方式與可信度說明

- 【原文】：uv 的 `docs/guides/tools.md`、`docs/concepts/tools.md`、`docs/concepts/python-versions.md`（經 `curl` + `grep` 只看到相關行，非整頁）；mcpb 的 `MANIFEST.md`、`README.md`、`examples/hello-world-uv/{manifest.json,pyproject.toml}`、GitHub API 的 release、tags、commits、issue #203；PyPI JSON。
- 【摘要】：docs.astral.sh 的其他頁（CLI 參考全文 727,638 字元，只讀了片段 250000–450000；環境變數、設定檔、安裝頁、解析頁）與 mcpb 的 issue #291、#84、PR #158、#206、Anthropic 支援文件，皆經 WebFetch 小模型摘要，非逐字。這些引述請視為「未逐字驗證」。
- Anthropic 支援頁 `12922929-building-desktop-extensions-with-mcpb` 取得 404；只用了 `10949351` 那頁。

## Sources

- [U1] https://docs.astral.sh/uv/guides/tools/ （另取原始碼：https://raw.githubusercontent.com/astral-sh/uv/main/docs/guides/tools.md）
- [U2] https://docs.astral.sh/uv/concepts/tools/ （另取原始碼：https://raw.githubusercontent.com/astral-sh/uv/main/docs/concepts/tools.md）
- [U3] https://docs.astral.sh/uv/concepts/python-versions/ （另取原始碼：https://raw.githubusercontent.com/astral-sh/uv/main/docs/concepts/python-versions.md）
- [U4] https://docs.astral.sh/uv/reference/cli/ （只讀到 offset 250000–450000 的片段，含 `uv tool run` 與 `uv tool install` 選項）
- [U6] https://docs.astral.sh/uv/concepts/configuration-files/
- [U7] https://docs.astral.sh/uv/getting-started/installation/
- [U8] https://docs.astral.sh/uv/concepts/resolution/
- [U9] https://docs.astral.sh/uv/pip/compatibility/
- [U10] https://docs.astral.sh/uv/reference/environment/
- [U11] https://docs.astral.sh/uv/concepts/projects/export/
- [U12] https://github.com/astral-sh/uv/issues/9864
- [U13] https://api.github.com/repos/astral-sh/uv/releases/latest
- [M1] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/MANIFEST.md
- [M2] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/manifest.json （同目錄 `pyproject.toml`）
- [M3] https://github.com/modelcontextprotocol/mcpb/issues/203 （API：https://api.github.com/repos/modelcontextprotocol/mcpb/issues/203 與 /comments）
- [M3a] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/README.md
- [M4a] https://github.com/modelcontextprotocol/mcpb/issues/84
- [M5] https://github.com/modelcontextprotocol/mcpb/pull/206
- [M6] https://github.com/modelcontextprotocol/mcpb/pull/158
- [M7] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/README.md
- [M8] https://github.com/modelcontextprotocol/mcpb/issues/291 （API：https://api.github.com/repos/modelcontextprotocol/mcpb/issues/291/comments）
- [M9] https://api.github.com/repos/modelcontextprotocol/mcpb/releases/latest （另：/tags、/commits?per_page=3）
- [A1] https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop
- [P1] https://pypi.org/pypi/imageio-ffmpeg/json 與 https://pypi.org/pypi/pillow/json
- 前置筆記：C:\myMCPs\.scratch\research\mcpb.md
