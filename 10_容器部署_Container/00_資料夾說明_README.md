# 10_容器部署_Container｜Docker 與 Kubernetes 部署（加分項）

把「後端＋兩個 YOLOv8 模型＋網頁儀表板」包成一個 Docker 映像，可用 Docker Compose 一鍵啟動，也可部署到 Docker Desktop 內建的 Kubernetes。
成果展主流程仍用根目錄 `啟動系統_StartSystem.bat`；本資料夾是額外的部署方式，兩者擇一執行（都使用 5000 埠）。

Containerised backend + YOLOv8 models + dashboard, runnable with Docker Compose or on Docker Desktop Kubernetes.

## 架構｜Architecture

| 元件 | 內容 |
|---|---|
| 映像 Image | `bobbq/aifish-backend:1.0`（python:3.11-slim、CPU 版 PyTorch、Flask、Ultralytics、OpenCV） |
| 資料 Volume | 資料庫、真實端圖庫、虛擬畫面放在 Volume／PVC，第一次啟動時從映像內的初始資料複製，容器重建資料不遺失 |
| 健康檢查 | 後端 `/health`；Docker HEALTHCHECK 與 K8s startup／readiness／liveness probe 都用它 |
| 自動重啟 | Compose：`restart: unless-stopped`；K8s：liveness probe 連續 3 次失敗或程序結束就自動重啟 Pod |
| Unity／監測站 | 不變，仍連 `http://<電腦IP>:5000`（容器把 5000 埠對外開放） |

## 批次檔｜Launchers（依序雙擊）

映像已放在 Docker Hub（bobbq/aifish-backend:1.0），也可以不建置，直接執行 02 或 05 時自動下載。

| 檔案 | 說明 |
|---|---|
| `01_建置映像_Build.bat` | 建置映像（第一次需下載 PyTorch，約 10～20 分鐘；logs\build.log） |
| `02_Docker啟動_ComposeUp.bat` | Docker Compose 啟動並打開儀表板 http://localhost:5000/ |
| `03_Docker停止_ComposeDown.bat` | 停止 Compose（資料保留在 Volume） |
| `05_K8s部署_Deploy.bat` | 部署到 Kubernetes（namespace aifish）：先把本機映像載入 kind 節點（免重新下載），完成後打開儀表板（logs\deploy.log） |
| `06_K8s自動重啟示範_SelfHeal.bat` | 故意讓後端程序結束，觀察 K8s 自動重啟（RESTARTS +1）與 /health 恢復 |
| `07_K8s移除_Delete.bat` | 移除 K8s 上的 AI Fish（刪除 namespace aifish） |

## 檔案｜Files

- `Dockerfile`、`Dockerfile.dockerignore`（只放入需要的檔案，金鑰與資料集不會進映像）、`entrypoint.sh`
- `docker-compose.yml`
- `k8s/`：`00-namespace`、`01-configmap`、`02-pvc`、`03-deployment`、`04-service`

## 實測紀錄（2026/12/12）

- 映像建置成功並推上 Docker Hub：https://hub.docker.com/r/bobbq/aifish-backend
- Docker Compose：/health 正常、儀表板資料完整
- Kubernetes：Pod Running、PVC Bound；結束後端程式後 RESTARTS 0→1，約 16 秒自動恢復

## 限制與下一步｜Limitations

- 資料庫為 SQLite，只能 1 個副本（replicas: 1、Recreate）；要水平擴充需改用 MySQL／PostgreSQL，並把 YOLO 推論拆成獨立服務。
- 樹莓派監測站維持原本 systemd 部署，未容器化。
