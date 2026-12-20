# 執行資料（自動產生）｜Runtime Data (auto-generated)

系統執行時自動寫入，不需手動編輯；刪除後重新啟動會自動重建（但實驗紀錄會消失）。
Written automatically while the system runs; do not edit by hand.

| 檔案／資料夾 | 中文說明 | English |
|---|---|---|
| `fish_ecosystem.db` | SQLite 資料庫：批次實驗、體型估測、偵測紀錄、設定（報告書數據都來自這裡，請保留） | SQLite database with all experiment records (keep it: the report numbers come from it) |
| `real_gallery/` | 儀表板真實端圖庫（資料集挑選的照片 roboflow/ 與上傳的照片 upload/） | Real-photo gallery shown on the dashboard |
| `sim_frames/` | Unity 最新的偵測畫面（給儀表板與監測站顯示） | Latest Unity detection frames |
| `gallery_log.txt` | 重建真實端圖庫的紀錄 | Gallery rebuild log |
| `遠端網址.txt`／`遠端網址_QR.png`／`監測站_QR.png` | 遠端觸控與監測站的網址與 QR Code | URLs and QR codes for the remote demo and the station |
