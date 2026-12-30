# ONYX-DiscFrame v1.0.2｜黑曜碟影

**讓每個 AI Agent 都能當電影導演。**

開源、離線優先的 AI 電影導演與製片技能包。把創意想法變成有計畫的分鏡，維持連戲、檢查素材，再把核准的鏡頭組成影片。生成畫面可以用你原本就在用的工具。

[下載 v1.0.2](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/download/v1.0.2/onyx-discframe-v1.0.2.zip) · [發布說明](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/tag/v1.0.2) · [English](README.md) · [MIT 授權](LICENSE)

![Python 3.10+ · 離線 · MIT](assets/status.svg) [![HOL Guard](https://hol.org/api/registry/badges/plugin?slug=onyx-discframe-contributors%2Fonyx-discframe&metric=release&format=svg)](https://hol.org/registry/plugins/onyx-discframe-contributors%2Fonyx-discframe?utm_source=hol_marketplace&utm_medium=plugins_badge&utm_campaign=plugins&utm_content=onyx-discframe-contributors%2Fonyx-discframe)

## 影片展示

https://github.com/user-attachments/assets/1d831dc3-95c5-4428-8c2f-60b5d94ae12d

## 像導演一樣思考

生成一段影片，不等於導一部片。每一鏡都要有存在的理由：它透露了什麼、怎麼改變觀眾的理解、為什麼在這一刻剪。

DiscFrame 給相容的 AI Agent 一套有條理的導演流程，不會取代它的影片生成引擎。

| 能力 | 幫 Agent 決定或完成什麼 |
|---|---|
| 場次決策卡 | 定出這場戲的目的、觀眾知道什麼、必留的事件，以及停留或剪掉的理由。v1.0.2 為選用。 |
| 六種蒙太奇 | 選一種手法，並說明為什麼否決另一種。 |
| 分鏡與連戲 | 記錄每鏡的用意、角色與素材參考、畫面方向和連戲限制。 |
| 動態檢查 | 確認成片鏡頭真的有動態，靜態圖充當的鏡頭會被擋下。 |
| 製作與組片 | 整合核准的片段、聲音和字幕，可以只重做部分鏡頭，並做交付檢查。 |

### 六種蒙太奇

| 手法 | 導演用途 |
|---|---|
| 敘事 | 推進事件和因果關係。 |
| 平行 | 並列不同的行動或想法，讓觀眾產生聯想。 |
| 交叉 | 交錯剪接不同行動，製造張力或揭露關係。 |
| 對比 | 用相反的畫面或處境產生意義。 |
| 節奏 | 用鏡頭長短和快慢，帶動觀眾的感受。 |
| 隱喻 | 讓畫面帶出字面以外的意思。 |

判斷過程見[敘事與蒙太奇指南](references/narrative-montage.md)（英文），包含何時停留、何時剪、何時留白。這些是導演判斷的指引，不是自動重剪，也不保證藝術品質。

## 製作流程

**想法 → 場次與分鏡決策 → 生成或匯入素材 → 連戲與動態檢查 → 組合核准的鏡頭 → 交付前檢查**

| 製作方式 | 怎麼進行 |
|---|---|
| 手動或雲端生成 | 把寫好的提示詞拿到 Google Flow 等工具生成，再把片段匯入。這個方式不需要本機生成引擎。 |
| 本機算圖 | 搭配另外安裝的 Blender 或 ComfyUI，使用技能包支援的轉接功能。 |
| 圖卡與混合製作 | 把核准的影片、3D 素材、HyperFrames 圖卡鏡頭、聲音和字幕組在一起。 |
| 離線預覽 | 用內建的幾何動態預覽、分鏡板和檢查功能，不需要模型或付費 API。 |

## 快速開始

**方式一：下載正式 ZIP（建議）**

下載 [onyx-discframe-v1.0.2.zip](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/download/v1.0.2/onyx-discframe-v1.0.2.zip) 並解壓縮，把整個 `onyx-discframe/` 資料夾放進 Agent 的技能目錄。[SKILL.md](SKILL.md) 要留在最外層，資料夾名稱必須和技能名稱完全一致。例如 Claude Code 的個人技能目錄是 `~/.claude/skills/`，Codex 是 `~/.agents/skills/`；其他 Agent 請查它自己的說明。

**方式二：用 Git**

```sh
git clone https://github.com/DJAndy0102/ONYX-DiscFrame.git onyx-discframe
cd onyx-discframe
```

如果用 GitHub 的 **Download ZIP** 下載 main 分支，請把解壓後的 `ONYX-DiscFrame-main` 資料夾改名為 `onyx-discframe`。

準備好 Python 3.10 以上，並把 FFmpeg 和 ffprobe 加入 PATH。先用 `cd` 進入 `onyx-discframe` 資料夾，再執行離線示範：

```sh
python scripts/demo.py
```

內建示範不用安裝 pip 套件，不用 API 金鑰，也不用連網。打開指令列出的 **board** 位置（或加上 `--open`），選 **Director Replay**，用 ← 和 → 逐鏡看。指令也會列出 MP4 的位置，搭配旁邊的 UTF-8 字幕檔一起看。這支 55 秒預覽用的是幾何色塊和剪接提示音，不是完成的電影畫面。要再跑一次請加上 `--overwrite`，會產生新版本並保留舊檔。

### 怎麼更新

技能包不會自動更新，也不會通知你有新版。想知道自己是不是最新版，打開 `SKILL.md`，把開頭的 `version` 和[最新版本](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/latest)比對。

- **下載 ZIP 安裝的人：** 先把自己的專案檔案搬出 `onyx-discframe` 資料夾，再用新版換掉整個資料夾。
- **用 git 安裝的人：** 在資料夾裡執行 `git pull`。

想收到新版通知，可以在 GitHub 專案頁上方選 **Watch → Custom → Releases**，需要 GitHub 帳號。

### 只產生分鏡板

```sh
python scripts/render_board.py --base-dir . --shotlist assets/templates/shotlist.example.json --output board.html
```

## v1.0.2 新功能

- 選用的場次決策卡，會檢查必留的劇情事件有沒有遺失。
- 六種蒙太奇的判斷指引，要說明選了哪種，也要說明否決了哪種。
- 可以匯入手動或雲端生成的素材，不需要本機生成引擎。
- 改善 HyperFrames 圖卡鏡頭出片和 Windows 相容性。
- 加強外部程式、檔案路徑和系統語音的安全處理，並加入自動安全掃描，鎖定 GitHub Actions 版本。

決策卡是選用的，既有專案不必為它修改計畫。完整內容見[更新紀錄](CHANGELOG.md)和[發布說明](https://github.com/DJAndy0102/ONYX-DiscFrame/releases/tag/v1.0.2)。

## 安全與驗證

v1.0.2 發布時的紀錄：

| 檢查 | 結果 |
|---|---|
| 跨平台測試 | Windows、macOS、Ubuntu（Python 3.10 到 3.13）和 Debian 12，13 項全部通過。 |
| 自動測試 | 每項執行 252 個測試，部分測試會依平台跳過。測試使用模擬的影片引擎。 |
| HOL 安全掃描 | 資料夾名稱正確時 100/100，收錄目錄用不同名稱時 94/100。不包含選用的 Cisco 深度檢查。 |
| 真實出片 | 在 Linux 用 HyperFrames 0.10.78 和 Blender 4.0.2 完成五鏡整合測試。這證明流程能跑，不代表藝術品質。 |

程式有改動時會執行跨平台測試，每次推送都會做安全掃描。GitHub Actions 鎖定在確切版本，並有相依套件更新檢查和安全問題回報流程。

[安全政策](SECURITY.md) · [掃描方法](docs/security-scan.md) · [測試報告](tests/TEST_REPORT.md)（以上為英文）

## 技術參考

各級離線能力、本機影片引擎、外部工具整合和完整指令，請看[英文首頁的 Technical reference](README.md#technical-reference) 和[指令說明](docs/contracts.md)。繁體中文可看 [AI 電影製作百科](references/ai-filmmaking-encyclopedia.zh-TW.md)。

## 已知限制

- DiscFrame 是導演與製片技能包，不含影片模型，也不是雲端影片服務。
- v1.0.2 的真 HyperFrames 和真 Blender 只在 Linux 測過，沒有在 Windows 或 macOS 測。v1.0.1 的 Blender 驗收用的是一台 Windows 電腦。ComfyUI 還沒通過實機成片驗收。
- HyperFrames 圖卡頁面會獨立算圖，圖片、字型和程式都要包在頁面裡。
- 導演評測是開發者自己設計的，成片的藝術品質還沒有驗證。決策卡通過或安全分數高，不代表電影品質，也不保證安全。
- v1.0.2 不會自動重剪，也不能做聲音先進或畫面先走的剪接（J-cut、L-cut）。
- 不同的顯示卡、模型、驅動程式、外部服務和藝術品質，都要在自己的專案裡驗證。

## 文件

[使用說明（英文）](docs/user-guide.md) · [English](README.md) · [技能說明](SKILL.md) · [指令說明](docs/contracts.md) · [相容性](docs/compatibility.md) · [測試報告](tests/TEST_REPORT.md) · [安全](SECURITY.md) · [更新紀錄](CHANGELOG.md) · [授權](LICENSE)

由台灣的 ONYX Creative Lab 製作。歡迎到 [GitHub Issues](https://github.com/DJAndy0102/ONYX-DiscFrame/issues) 回饋或參與。
