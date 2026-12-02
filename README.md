# 組別:

B05
# 專題:

基於AI影像辨識之虛擬魚隻體型估測與智慧監測系統
# 指導教授:

楊泰寧 博士
# 研究背景:

實務需求：家中台灣鯛魚塭
量魚靠飼料商、技術員到場評估；人力不足，需常巡池。
飼料占生產成本 40%～60%，投餵量要依魚的體重推估。

# 研究動機:

* 人工量測費時且傷魚:
傳統要撈魚、麻醉、量尺、過磅，耗人力又造成緊迫與損傷，無法大量、連續進行。
* 水下影像估測困難
光線衰減、水質混濁、魚體相互遮蔽，加上缺乏深度資訊，單張2D影像難以換算真實尺寸。
* 缺乏可量化驗證的方法
真實水下影像幾乎沒有「體長真值」標註，估測準不準無從得知，研究難以客觀評估。
* 本專題目標：
不撈魚，用 AI 影像辨識估出整批魚的體長與體重，並以 Unity 虛擬魚池（每尾真值已知）量化誤差。

# 技術開發工具:

# *軟體:
  
Unity 2022＋C#：
建立 3D 虛擬魚池，Boids 演算法讓魚群自然游動，每秒擷取畫面並輸出每尾體長與深度

YOLOv8n（Ultralytics）：
以 Unity 合成影像與真實吳郭魚照片，在 Colab T4 分別訓練兩個偵測模型

Python Flask＋SQLite：
REST API 接收畫面並執行偵測與體型估測，批次樣本與結果存入資料庫

Vue 3＋Chart.js：
Web 儀表板 5 個分頁，即時顯示指標、體長分布、批次實驗與跨域對照

# *硬體:

樹莓派 4＋Arduino UNO：
Django 監測站讀取結果，LED 燈號與蜂鳴器提示可信度，SG90 投餵時亮 RGB 藍燈

# 系統架構:

*AI FISH 架構圖:

<img width="800" height="500" alt="image" src="https://github.com/user-attachments/assets/c92a72a7-4819-47c4-88b2-913a0eab05ae" />

*運作腳本流程:

<img width="800" height="500" alt="image" src="https://github.com/user-attachments/assets/3f3ac0f5-d20f-4002-92b6-b1068f728ee9" />

真實端與跨域 (結果照片)

<img width="600" height="300" alt="image" src="https://github.com/user-attachments/assets/e5c6aada-aa99-45dc-8dd2-a194c9061378" />

虛擬端(孿生)

<img width="800" height="300" alt="image" src="https://github.com/user-attachments/assets/85aef8a8-b1bd-4f4f-b267-ed4d835c1ad9" />













