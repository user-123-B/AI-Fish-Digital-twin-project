# ============================================================================
# 檔案 File：wsgi.py
# 中文：WSGI 入口（Django 預設）
# English: WSGI entry point (Django default)
# 執行／位置 Usage：Django
# ============================================================================
"""建立供 WSGI 伺服器載入的 Django application 物件。"""

import os

from django.core.wsgi import get_wsgi_application

# 指定本專案的 Django 設定模組，供 WSGI 啟動流程載入。
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'webmonitor.settings')

# 將 Django 專案包裝為 WSGI 伺服器可呼叫的應用程式。
application = get_wsgi_application()
