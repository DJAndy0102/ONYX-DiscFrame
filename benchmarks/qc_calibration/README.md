# Motion Gate v2 Regression Calibration Set (`benchmarks/qc_calibration/`)

> **重要聲明**：校準集通過率僅代表該批樣本基準，不代表對所有真實影片零誤判。

本目錄提供精簡、免大型二進位檔入庫的 FFmpeg 合成動態校準集，用於驗證 `scripts/core/motion_gate.py` 的像素動態判定邊界：

1. **已知通過 (`known_pass`)**
   - `known_pass_real_camera_parallax`：多平面視差真實運鏡／物體運動。
   - `known_pass_restrained_closeup_performance`：明確宣告 `production_intent: "performance"` 搭配 `allow_low_motion: true` 與非空 `low_motion_reason` 的克制近景微表情表演（`mean_mad >= 0.15`）。
2. **已知失敗 (`known_fail`)**
   - `known_fail_pure_static`：完全凍結靜態畫面（`mean_mad < 0.15`，即使標記 `performance` + `allow_low_motion: true` 仍強制硬阻擋）。
   - `known_fail_static_plus_rain`：靜態底圖疊加高頻雨滴／雜訊偽裝。
   - `known_fail_14s_tail_6s_frozen`：14 秒長鏡頭於後 6 秒完全凍結（驗證全片均勻取樣消除 8 秒盲區）。
3. **易誤判邊界 (`false_positive_prone`)**
   - `edge_declared_slow_pan`：真實 M2/M3 引擎且分鏡明確宣告 `camera_move: "pan"` 之緩慢搖鏡（降級為附量測數值的 `WARN_DECLARED_CAMERA_WARP` 警告放行；未宣告者仍維持防 Ken Burns 攔截）。
   - `edge_declared_optical_zoom`：真實 M2/M3 引擎且分鏡明確宣告 `camera_move: "zoom"` 之光學變焦（降級為警告放行）。

## 執行方式

```bash
python benchmarks/qc_calibration/calibrate.py --json
```
