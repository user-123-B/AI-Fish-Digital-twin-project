# ============================================================================
# 檔案 File：Dockerfile
# 中文：AI Fish 後端容器映像：Flask 後端＋YOLOv8 兩個模型＋網頁儀表板（CPU 推論）
# English: AI Fish backend image: Flask backend + both YOLOv8 models + web dashboard (CPU inference)
# 執行／位置 Usage：由 01_建置映像_Build.bat 執行（建置內容以專案根目錄為準）
#   docker build -f 10_容器部署_Container/Dockerfile -t bobbq/aifish-backend:1.0 .
# ============================================================================
FROM python:3.11-slim

# TZ：紀錄時間用台灣時間；PYTHONUNBUFFERED：日誌即時輸出（docker logs / kubectl logs 看得到）
ENV TZ=Asia/Taipei \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    YOLO_CONFIG_DIR=/tmp/Ultralytics

# OpenCV 需要的系統函式庫；tini 當 1 號行程（轉送停止訊號、回收子行程，讓重啟示範可以正常結束後端）；curl 給健康檢查用
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 tini curl tzdata \
    && rm -rf /var/lib/apt/lists/*

# 先裝 CPU 版 PyTorch（比 GPU 版小很多），再裝後端套件；套件層放在程式碼前面，改程式重新建置時不用重新下載
RUN pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install flask flask-cors ultralytics opencv-python-headless numpy

WORKDIR /app
# 資料夾名稱與電腦上的專案相同，後端的 paths.py 不用修改
COPY ["2_後端_Backend/", "/app/2_後端_Backend/"]
COPY ["1_儀表板_Dashboard/index.html", "/app/1_儀表板_Dashboard/index.html"]
COPY ["5_模型權重_Models/best_sim.pt", "5_模型權重_Models/best_real.pt", "/app/5_模型權重_Models/"]
# 執行資料（資料庫、真實端圖庫、虛擬端畫面）先放在 _seed_runtime；第一次啟動時才複製到掛載的資料夾，之後資料都留在掛載區
COPY ["7_執行資料_Runtime/fish_ecosystem.db", "/app/_seed_runtime/fish_ecosystem.db"]
COPY ["7_執行資料_Runtime/real_gallery/", "/app/_seed_runtime/real_gallery/"]
COPY ["7_執行資料_Runtime/sim_frames/", "/app/_seed_runtime/sim_frames/"]
COPY ["10_容器部署_Container/entrypoint.sh", "/app/entrypoint.sh"]
RUN sed -i 's/\r$//' /app/entrypoint.sh && chmod +x /app/entrypoint.sh

EXPOSE 5000
# 健康檢查：每 15 秒問一次 /health，連續 3 次失敗就標成 unhealthy（模型載入約需 30 秒，所以給 90 秒啟動緩衝）
HEALTHCHECK --interval=15s --timeout=5s --start-period=90s --retries=3 \
    CMD curl -fs http://localhost:5000/health || exit 1
ENTRYPOINT ["/usr/bin/tini", "--", "/app/entrypoint.sh"]
