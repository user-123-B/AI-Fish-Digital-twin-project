# ============================================================================
# 檔案 File：apps.py
# 中文：Django 應用設定：網站啟動時開始背景監控
# English: Django app config: starts the background monitor when the site starts
# 執行／位置 Usage：自動載入
# ============================================================================
"""devices 應用程式設定：Django 啟動時就開始背景監控。"""

import os
import sys

from django.apps import AppConfig


class DevicesConfig(AppConfig):
    name = 'devices'

    def ready(self):
        # runserver 的實際服務程序（RUN_MAIN=true）一啟動就開始背景監控，
        # 沒有人開網頁也會持續讀取專題後端、控制 LED 與投餵。
        # 用 --noreload 啟動（開機自動啟動服務）時沒有 RUN_MAIN，也要啟動背景監控
        if os.environ.get('RUN_MAIN') == 'true' or ('runserver' in sys.argv and '--noreload' in sys.argv):
            from . import monitor
            monitor.ensure_started()
