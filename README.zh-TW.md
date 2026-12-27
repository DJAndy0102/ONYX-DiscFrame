# ONYX DiscFrame V1｜黑曜碟影 AI 電影導演工具

[English](README.md) · [操作與契約](docs/contracts.md) · [驗收紀錄](tests/TEST_REPORT.md) · [授權](LICENSE)

![Python 3.10+ · 離線 · MIT](assets/status.svg)

> 「拍一支 12 秒直式手錶廣告，先拍銅色錶圈。前兩鏡保留，第三鏡慢慢拉遠。」

把含 SKILL.md 的完整資料夾放進支援技能的 Agent，直接說出想拍的內容。宿主負責理解需求、提供視覺素材與生成能力。技能負責規劃、連戲檢查、節奏預演和組合已核准的素材。

![左側為內建節奏預演，右側是外部 Canvas 手錶廣告](assets/aure.gif)

**左側為內建離線預演，右側為另外繪製的 Canvas 動畫。** 兩邊沿用[同一份四鏡分鏡](examples/aure.json)，每鏡三秒。下方一鍵示範另用餐廳九鏡故事，展示如何找出電梯口多出的餐桌與走廊入鏡錯誤。執行 demo 不會直接生成手錶廣告。

## 一行啟動

先把技能下載到名為 `onyx-discframe` 的資料夾。資料夾名稱必須和 SKILL.md 的 `name` 欄位一致。用 clone 並指定資料夾名稱：

```sh
git clone https://github.com/DJAndy0102/ONYX-DiscFrame.git onyx-discframe
cd onyx-discframe
```

若改用 GitHub 的 **Download ZIP**，請把解壓出來的 `ONYX-DiscFrame-main` 資料夾改名為 `onyx-discframe`。若[版本頁面](https://github.com/DJAndy0102/ONYX-DiscFrame/releases)已發布附檔 ZIP，解壓後就是 `onyx-discframe/` 資料夾。安裝 Python 3.10 以上，讓系統能找到 ffmpeg 與 ffprobe。Windows 可將 python 換成 py。無須安裝 pip 套件、提供金鑰或連網。

```sh
python scripts/demo.py
```

1. 用瀏覽器開啟 指令回傳的 **board** 路徑，或執行時加上 `--open`，按左右鍵或點鏡頭切換。Director Replay 顯示修復過的兩個錯誤。
2. 指令輸出的 movie 是 55 秒 MP4 路徑。同目錄的 SRT 可由播放器載入。幾何色塊表示走位，提示音表示剪接點。
3. 再次執行請加 `--overwrite`。舊版預演保留在 builds 內，manifest.json 指向最新版本。每次發布都會增加磁碟用量。

| 層級 | 條件 | 可交付內容 |
|---|---|---|
| L0 | 只有 Python | 分鏡檢核、離線網頁、評測與評分表 |
| L1 | 加入 FFmpeg | 幾何動態預演、節拍、字幕 |
| L2 | 自備影片 | 組片和選配的四類音軌混音 |
| L3 | 宿主另有授權工具 | 由宿主生成素材並人工驗收 |

## 常用指令

```sh
python scripts/render_board.py --base-dir . --shotlist assets/templates/shotlist.example.json --output board.html
python scripts/validate_shotlist.py assets/templates/shotlist.example.json --json
python scripts/qc_score.py assets/templates/shotlist.example.json --template
python scripts/run_benchmark.py --self-test
python -m unittest discover -s tests -v
```

僅需分鏡板可直接執行第一行。使用者或宿主 AI 提供結構化分鏡。實際觀看影片後填入分數，以 `python scripts/qc_score.py scores.json --shotlist plan.json` 檢查。未提供評分時顯示 QC pending。內建 animatic 可離線預演；選用本機轉接器則需另行安裝對應渲染引擎。本套件不附模型權重、付費雲端 API 實作或自動藝術評分。範例素材路徑為示意。

要安裝為 Agent Skill，請將 onyx-discframe 整個資料夾複製到宿主的 skills 目錄。請保留目錄結構，資料夾名稱維持 `onyx-discframe` 以符合技能的 `name`，確認授權後再用於正式作品。

## V1｜免 MCP 本機真實動態引擎與防投影片閘門

具備檔案與命令列操作權限的相容 Agent，可不依賴影片 MCP 探測並調度本機動態引擎。正式電影交付須通過真實動態檢查，**不得以靜態圖片推拉（Ken Burns）冒充電影**；通過動態檢查不代表藝術品質合格：

```sh
# 1. 探測本機顯卡（AMD ROCm / NVIDIA CUDA）、ComfyUI、本地模型與 Blender
python scripts/probe_env.py

# 2. 自動掛載本機可用動態引擎規劃分鏡
python scripts/director.py --shotlist examples/aure.json --auto-detect

# 3. 免 MCP 檢查本機 ComfyUI 節點依賴並產出真實動態鏡頭（僅限 127.0.0.1 本機迴路）
python scripts/adapters/comfyui_adapter.py --workflow assets/workflows/wan22_ti2v_5b.workflow.json --schema assets/workflows/wan22_ti2v_5b.schema.json --deps-check

# 4. 交付前執行防投影片真動態閘門（攔截 M1 靜態圖冒充成片）
python scripts/core/motion_gate.py --manifest delivery.json --mode film
```

詳細部署與實景勘景規範見 [能力補全指南](references/capability-provisioning.md) 與 [實景查證閘門](references/reality-grounding-gate.md)。

## 一鍵實機健檢與 11 鏡驗收劇本

```sh
python scripts/doctor.py
python scripts/validate_shotlist.py examples/rainy_last_bus.json
```

開拍前執行 `scripts/doctor.py` 可一次確認 FFmpeg 實測（攔截 Windows 沙盒異常）、實測可用的硬體編碼器、GPU 檔位（`requires_gguf` 與啟動參數）、ComfyUI `UnetLoaderGGUF` 節點、30 秒硬體預算規劃與磁碟空間；並內建 35 秒 9:16 11 鏡標準驗收劇本 `examples/rainy_last_bus.json`（含 `chain_from` 跨鏡連戲與配音字幕）。

## 推薦製片路線與外部串接

`ONYX DiscFrame V1` 定位為**製片中控台、連戲守門員、像素動態閘門與自動化後製剪輯線**，可自由搭配外部引擎與專業軟體：

- **雲端 AI 影片 API（Veo / Kling / Runway / Luma / Hailuo / Seedance / Sora）**：先跑分鏡與首幀定妝（Stills-First Gate）並用 `director.py --remaining <預算>` 控費，再把 API 回傳片段交由技能包驗動態、混音配字幕與 `--replace` 局部重剪。
- **本機 ComfyUI（`M3_NEURAL_VIDEO`）**：透過 `127.0.0.1:8188` 全自動上傳首幀、採 `VAEDecodeTiled` 與 AMD `--fp16-vae`、爆顯存自動降階重試（`4n+1`）與 `chain_from` 末幀銜接。
- **Blender 載入真實 3D 資產（`M2_3D_RENDER`）**：在 Blender 鏡頭腳本中重用合法授權的角色、道具與場景資產。`--asset-glb` / `--asset-fbx` 是內附 Blender 範本的參數；`.blend` 資產可由自訂腳本載入。使用 `director.py --render ... --blender-script ...` 調度渲染，每一鏡的分鏡資料會經 `ONYX_SHOT_CONTEXT` 交給你的腳本。沒有提供 `--blender-script` 時，內附範本只供預演，不會被當成正式成片交付。資產重用有助於角色與產品一致性，但不能保證完全一致。
- **混血多引擎與動態圖形**：同一份 `shotlist.json` 可依 `production_intent` 混剪人物演技鏡、3D 產品鏡與 `HyperFrames` / Remotion 字卡動效鏡，並支援外部錄音室配音／音效 WAV 混音與母帶輸出審查。

## 發布驗收與限制

離線 CI 已驗證 Windows、Ubuntu、macOS（Python 3.10～3.13）與 Debian 12，共 13 個 Job。詳見[驗收紀錄](tests/TEST_REPORT.md)的各平台跳過項目及測試範圍。以上 CI 結果屬於 V1.0.0。V1.0.1 的實機驗收在一台 Windows 電腦上進行：Blender 成片已實機完成並通過人工驗收，ComfyUI 成片尚未通過實機驗收。變更列於[更新紀錄](CHANGELOG.md)。實際 GPU、驅動、模型、外部服務及藝術品質仍須針對專案驗證。本套件不內附真人級演員、動畫資產或外部生成引擎；上方 GIF 是節奏預演及獨立示意動畫，不是一鍵電影品質評測。

下一版正在審查，新增選用的場次決策卡、六種蒙太奇的判斷方法（[說明](references/narrative-montage.md)），以及每次改動都會執行的[安全掃描](docs/security-scan.md)。決策卡只記錄導演決定，不會自動剪片；通過檢查也不代表藝術品質合格。

完整四步 SOP 與母帶交付審查清單見 [製片路線、外部串接與輸出審查指南](references/production-routes-and-integrations.md)。
