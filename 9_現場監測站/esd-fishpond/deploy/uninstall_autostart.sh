#!/bin/bash
# 取消開機自動啟動監測站
sudo systemctl disable --now esd-fishpond.service
sudo rm -f /etc/systemd/system/esd-fishpond.service
sudo systemctl daemon-reload
echo "已取消開機自動啟動"
