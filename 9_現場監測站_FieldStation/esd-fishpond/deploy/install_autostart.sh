#!/bin/bash
# ============================================================================
# 檔案 File：install_autostart.sh
# 中文：設定樹莓派開機自動啟動監測站（systemd 服務）
# English: Installs the systemd service that starts the station on boot
# 執行／位置 Usage：bash deploy/install_autostart.sh
# ============================================================================
# install_autostart.sh — 讓魚池現場監測站「樹莓派一開機就自動啟動」（不需要螢幕）
# 用法（在樹莓派執行一次即可）：
#   cd ~/esd-fishpond && bash deploy/install_autostart.sh
# 之後只要插電開機，約 30 秒後平板／手機／筆電就能開 http://<樹莓派IP>:8000/
set -e
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
RUN_USER="${SUDO_USER:-$USER}"
PY="$APP_DIR/.venv/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)"

echo "▶ 監測站資料夾：$APP_DIR"
echo "▶ 執行使用者：$RUN_USER（要在 gpio、dialout 群組才能控制 GPIO 與序列埠）"
sudo usermod -aG gpio,dialout "$RUN_USER" || true

# 1. 停用舊的「觸控螢幕全螢幕」開機設定（已拿掉 7 吋螢幕）
if [ -f "/home/$RUN_USER/.config/labwc/autostart" ]; then
  sed -i '/kiosk-local.sh/d' "/home/$RUN_USER/.config/labwc/autostart" && echo "▶ 已移除舊的全螢幕開機設定"
fi
pkill -f "manage.py runserver" 2>/dev/null || true

# 2. 建立 systemd 服務：開機自動啟動、當掉 5 秒後自動重啟
sudo tee /etc/systemd/system/esd-fishpond.service >/dev/null <<UNIT
[Unit]
Description=AI Fish 魚池現場監測站（Django :8000）
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
WorkingDirectory=$APP_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=$PY manage.py runserver 0.0.0.0:8000 --noreload
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable --now esd-fishpond.service
sleep 4
systemctl --no-pager --lines=3 status esd-fishpond.service || true

IP="$(hostname -I | awk '{print $1}')"
echo
echo "=================================================="
echo "  監測站網址：http://$IP:8000/"
echo "  平板／手機要和樹莓派連同一個網路（建議手機熱點）"
echo "  筆電執行專題資料夾的「監測站QR_StationQR.bat」即可產生 QR Code"
echo "=================================================="
command -v qrencode >/dev/null && qrencode -t ANSIUTF8 "http://$IP:8000/"
