# ============================================================================
# 檔案 File：urls.py
# 中文：網址路由：頁面與各 API 的對應
# English: URL routing for the page and APIs
# 執行／位置 Usage：Django
# ============================================================================
"""devices 路由。"""

from django.urls import path

from . import views

urlpatterns = [
    path('', views.fishpond_page, name='fishpond_page'),                   # 魚池監測（唯一頁面）
    # LED、模式、事件
    path('control8leds/<str:cmd>', views.control8leds, name='control8leds'),
    path('api/mode/<str:mode>', views.api_mode, name='api_mode'),
    path('api/events', views.api_events, name='api_events'),
    path('api/hw', views.api_hw, name='api_hw'),
    path('api/rgb/test', views.api_rgb_test, name='api_rgb_test'),     # 手動測試 RGB 藍燈＋叮咚                          # LED／投餵器即時狀態（畫面動畫同步）
    # 魚池：可信度、投餵、設定、Unity 畫面
    path('api/fish/status', views.api_fish_status, name='api_fish_status'),
    path('api/fish/config', views.api_fish_config, name='api_fish_config'),
    path('api/fish/feed', views.api_fish_feed, name='api_fish_feed'),
    path('api/fish/refresh', views.api_fish_refresh, name='api_fish_refresh'),
    path('api/fish/history', views.api_fish_history, name='api_fish_history'),
    path('api/fish/frame', views.api_fish_frame, name='api_fish_frame'),
    path('api/fish/frame.jpg', views.api_fish_frame_img, name='api_fish_frame_img'),
    # 水質（模擬感測器）：最新讀值、趨勢、展示情境
    path('api/water', views.api_water, name='api_water'),
    path('api/water/scenario', views.api_water_scenario, name='api_water_scenario'),
]
