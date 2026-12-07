#!/bin/bash
# ============================================================================
# 檔案 File：uninstall_autostart.sh
# 中文：取消開機自動啟動
# English: Removes the auto-start service
# 執行／位置 Usage：bash deploy/uninstall_autostart.sh
# ============================================================================
# 取消開機自動啟動監測站
sudo systemctl disable --now esd-fishpond.service
sudo rm -f /etc/systemd/system/esd-fishpond.service
sudo systemctl daemon-reload
echo "已取消開機自動啟動"
