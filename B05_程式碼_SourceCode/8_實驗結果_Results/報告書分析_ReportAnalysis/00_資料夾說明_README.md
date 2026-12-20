# 報告書分析程式｜Report Analysis

重算報告書引用的數字與圖；結果寫在本資料夾的 .txt。Scripts that reproduce the numbers in the report.

| 檔案 File | 中文說明 | English |
|---|---|---|
| `20_報告書數據分析.py` | 報告書數據重算：從資料庫重新計算報告書引用的數字（可重現） | Recomputes every number quoted in the report from the database (reproducible) |
| `21_真實端混淆矩陣.py` | 真實端混淆矩陣：用 best_real.pt 對 178 張測試影像推論並畫混淆矩陣 | Real-side confusion matrix on the 178 test images using best_real.pt |
| `22_邏輯補強分析.py` | 邏輯補強分析：固定拍攝距離的可行性、樣本指標能否判斷估測好壞（只讀資料庫） | Supplementary analysis: fixed-distance feasibility and whether sample statistics can predict error (read-only) |
