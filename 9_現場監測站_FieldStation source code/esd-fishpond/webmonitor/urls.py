# ============================================================================
# 檔案 File：urls.py
# 中文：Django 專案網址總表
# English: Django project URL table
# 執行／位置 Usage：Django
# ============================================================================
"""專案根路由：全部交給 devices 應用程式。"""

from django.urls import include, path

urlpatterns = [
    path('', include('devices.urls')),
]
