# ============================================================================
# 檔案 File：asgi.py
# 中文：ASGI 入口（Django 預設）
# English: ASGI entry point (Django default)
# 執行／位置 Usage：Django
# ============================================================================
"""建立供 ASGI 伺服器載入的 Django application 物件。"""

import os

from django.core.asgi import get_asgi_application

# 指定本專案的 Django 設定模組，供 ASGI 啟動流程載入。
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'webmonitor.settings')

# 將 Django 專案包裝為 ASGI 伺服器可呼叫的應用程式。
application = get_asgi_application()
