#!/usr/bin/env python
# ============================================================================
# 檔案 File：manage.py
# 中文：Django 管理指令入口（啟動網站、資料庫遷移、執行測試）
# English: Django management entry point (run server, migrations, tests)
# 執行／位置 Usage：python manage.py runserver 0.0.0.0:8000
# ============================================================================
"""Django 管理指令入口，供執行測試、資料庫遷移與開發伺服器等操作。"""
import os
import sys


def main():
    """設定 Django 專案並轉交命令列參數給管理指令。"""
    # 未指定時使用本專案的設定模組，讓 manage.py 可直接執行。
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'webmonitor.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        # 保留原始匯入錯誤，並提供虛擬環境或安裝套件的檢查方向。
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    # 只有直接執行此檔案時才啟動管理指令。
    main()
