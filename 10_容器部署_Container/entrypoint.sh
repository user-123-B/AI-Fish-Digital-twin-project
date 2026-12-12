#!/bin/sh
# ============================================================================
# 檔案 File：entrypoint.sh
# 中文：容器啟動腳本：第一次啟動時把預設資料（資料庫、圖庫）放進掛載的資料夾，再啟動後端
# English: Container entrypoint: seed the mounted runtime folder on first start, then run the backend
# 執行／位置 Usage：Dockerfile 的 ENTRYPOINT（由 tini 啟動）
# ============================================================================
set -e
RT="/app/7_執行資料_Runtime"
mkdir -p "$RT"
if [ ! -f "$RT/fish_ecosystem.db" ]; then
    echo "[AI Fish] 第一次啟動：放入預設資料庫與圖庫"
    cp -r /app/_seed_runtime/. "$RT/"
fi
cd /app
exec python "/app/2_後端_Backend/03_flask_backend.py"
