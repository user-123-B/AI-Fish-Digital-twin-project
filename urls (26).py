"""專案根路由：全部交給 devices 應用程式。"""

from django.urls import include, path

urlpatterns = [
    path('', include('devices.urls')),
]
