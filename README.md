# 組別:
B05
# 專題題目: 
基於AI影像辨識之虛擬魚隻體型估測與智慧監測系統
# 指導教授:
楊泰寧 博士
# 組員: 
資工4B張育嘉、 資工4B猶韋森
# 研究背景:
實務需求：家中台灣鯛魚塭
量魚靠飼料商、技術員到場評估；人力不足，需常巡池。飼料占生產成本 40%～60%，投餵量要依魚的體重推估。                                                        
# 動機:
*人工量測費時且傷魚:

傳統要撈魚、麻醉、量尺、過磅，耗人力又造成緊迫與損傷，無法大量、連續進行。

*水下影像估測困難:

光線衰減、水質混濁、魚體相互遮蔽，加上缺乏深度資訊，單張2D影像難以換算真實尺寸。

*缺乏可量化驗證的方法:

真實水下影像幾乎沒有「體長真值」標註，估測準不準無從得知，研究難以客觀評估。

# 本專題目標：

不撈魚，用 AI 影像辨識估出整批魚的體長與體重，並以 Unity 虛擬魚池（每尾真值已知）量化誤差。
# 軟體開發工具:
*Visual studio code

*深度學習框架：PyTorch 2.1

*Unity 2022＋C#：建立 3D 虛擬魚池，Boids 演算法讓魚群自然游動，每秒擷取畫面並輸出每尾體長與深度

*YOLOv8n（Ultralytics）：以 Unity 合成影像與真實吳郭魚照片，在 Colab T4 分別訓練兩個偵測模型

*Python Flask＋SQLite：REST API 接收畫面並執行偵測與體型估測，批次樣本與結果存入資料庫

*Vue 3＋Chart.js：Web 儀表板 5 個分頁，即時顯示指標、體長分布、批次實驗與跨域對照

*3D平台：
最終方案：Unity（上手快）Visual studio 2022
適合初學者

*AI模型：
roboflow AI 資料視覺化與標註管理平台呈現
YOLOv8 Nano：魚類偵測

# 硬體開發工具:
*樹莓派 4＋Arduino UNO：Django 監測站讀取結果，LED 燈號與蜂鳴器提示可信度，SG90 投餵時亮 RGB 藍燈
# 系統架構圖:
<img width="800" height="500" alt="image" src="https://github.com/user-attachments/assets/bba3d447-4f4d-4281-ba66-e927cbb6f090" />

# 運作腳本訊息流程
<img width="800" height="500" alt="image" src="https://github.com/user-attachments/assets/bc0bd555-1dd4-4547-9056-b38f7e4541b1" />

# AI FISH 五層示意圖:
<img width="400" height="300" alt="image" src="https://github.com/user-attachments/assets/3c0eb56e-ba8c-4207-be10-ea9c3fd88573" />

# 2虛實孿生系統架構圖層:
<img width="800" height="500" alt="image" src="https://github.com/user-attachments/assets/54f32f90-8f4f-4e68-a902-08e10ed6f939" />

# 3.現場監測站架構層:
<img width="800" height="400" alt="image" src="https://github.com/user-attachments/assets/51681966-8bc2-428e-a90f-cb5be827e66e" />

# 估測流程圖
<img width="1000" height="200" alt="image" src="https://github.com/user-attachments/assets/3089e0d9-a3a7-4796-a3af-ce8d2e1d02c9" />

# 真實端與跨域(水中吳郭魚照片)
<img width="500" height="300" alt="image" src="https://github.com/user-attachments/assets/c99dfd46-a699-4f25-9485-1e094971054f" />
