# 組別：
B05

# 專題：

基於AI影像辨識之虛擬魚隻體型估測與智慧監估測系統 (數位孿生)

副標：(虛實雙生整合與嵌入式閉環控制應用)

實體狀態同步映射到虛擬端（Physical-to-Virtual）

虛擬推論反向驅動實體端（Virtual-to-Physical）

# 指導教授：

楊泰寧 博士

# 研究背景：

實務需求：家庭背景有成員職業是漁業漁業(台灣鯛魚塭)量魚靠飼料商、技術員到場評估；人力不足，需常巡池。飼料佔生產成本40%～60%，投餵量要依魚的體重推估，有配合團隊做相關團隊做損失系統降低損失成本，也啟示了我第一個專題方向生活中的例子。從生活問題中尋找AI，而AI給我們改變我們生活的方法。
研究機構：
* 人工量測費時且魚：

傳統要撈魚、麻醉、量尺、過磅，耗人又造成緊迫與損傷，無法大量、連續進行

* 水下影像估計困難

光線衰敗、水質混濁、魚體互相遮蔽，加上缺乏深度資訊，單張2D影像難以計算真實尺寸

* 缺乏可量化驗證方法

真正的水下影像沒有「體長真值」標註，估計準不準無從得知，研究難以客見評估

# 本專題目標：

不撈魚，以AI影像估價整批魚的體長與重量，以Unity虛擬魚池（每尾真值已知）估算。

➤ 虛擬魚池：Unity生成體長已知的魚群，提供每個尾真值以測量托盤

➤ AI 截取：YOLOv8 一次框出整群魚，並以真實吳郭魚照片驗證

➤ 體型估價：框寬 × 深度 ÷ 焦距換算體長，W = a·L^b 推估權重

➤ 智慧監測：儀表板呈現結果，監測站以燈號與聲音提示，可信才投餵

➤ 產業價值：呼應工業5.0以人為主；不撈魚累積成長（SDG 2 永續糧食生產）、依體重投入（SDG 12 資源有效利用）

# 技術開發工具：

# *軟體:

Unity 2022＋C#：建立3D虛擬魚池，Boid演算法讓魚群自然遊動，每秒抓取畫面並輸出每尾體長與深度

YOLOv8n（Ultralytics）：以Unity合成影像與真實吳郭魚照片，在Colab T4分別訓練兩個探測模型

Python Flask＋SQLite：REST API接收擷取並執行偵測與體型估測，大量樣本與結果存入資料庫

Vue 3＋Chart.js：Web儀表板5個分頁，即時顯示指標、體長分佈、大量實驗與跨域對照

# *硬體：

樹莓派 4＋Arduino UNO：

Django 監測站讀取結果，LED 燈號與蜂鳴器提示可信度，SG90 投餵時亮 RGB 藍燈

<img width="630" height="354" alt="image" src="https://github.com/user-attachments/assets/4c4f08b2-b2ad-42e6-b428-f7c495ab2c1d" />


# 系統架構：

# AI FISH 架構圖：

<img width="1856" height="1025" alt="image" src="https://github.com/user-attachments/assets/7eecdc9d-c36e-4465-9091-2a5d88212d20" />


# 運送製作流程：

<img width="1840" height="1023" alt="image" src="https://github.com/user-attachments/assets/1b0bfb7d-6caa-4d92-b391-05d3288b369c" />


# 真實端與跨域（結果照片）

<img width="845" height="418" alt="image" src="https://github.com/user-attachments/assets/1133f56d-bfdb-4840-a343-219d091316a4" />

<img width="891" height="469" alt="image" src="https://github.com/user-attachments/assets/0e53c8fc-f75b-43b2-9939-acb408030147" />


# 虛擬端(孿生)

<img width="1048" height="486" alt="image" src="https://github.com/user-attachments/assets/6867209f-fe0c-4b13-b5be-b7d414ba8293" />

# 容器化 D&K

<img width="1100" height="800" alt="AI_Fish_容器部署架構圖-容器化部署架構 drawio" src="https://github.com/user-attachments/assets/89551128-2ed5-4700-a142-f863facfc362" />

<img width="1100" height="800" alt="AI_Fish_容器部署架構圖-容器部署運作腳本 drawio" src="https://github.com/user-attachments/assets/e6727f19-c228-490f-8aba-73ebadc2c9f8" />


<img width="1600" height="900" alt="image" src="https://github.com/user-attachments/assets/abaf80d6-389e-49f8-b1ce-94cebe03b7e3" />

# 示範鏈接DEMO

初版: https://drive.google.com/file/d/1Ie_TOulRevKay6cq_fSCEi8pSsZ6PcFt/view?usp=drive_link

最終版:https://drive.google.com/file/d/1bd5J-cSPvFKUBnho_XynTJXhhlNrxMdr/view?usp=drive_link



https://github.com/user-attachments/assets/c00f81e1-0fb8-477a-a00c-6df967b8bc6f

