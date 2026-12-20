# ============================================================================
# 檔案 File：settings.py
# 中文：Django 專案設定
# English: Django project settings
# 執行／位置 Usage：Django
# ============================================================================
"""魚池現場監測站（Django）專案設定。"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# 只在校園／手機熱點的區域網路使用；不對外公開
SECRET_KEY = 'django-insecure-v%his4=(c1ouaot)ul-b2^-(vs8e-vfc&dgk*o)27mtdg^$h!6'
DEBUG = True
ALLOWED_HOSTS = ['*']          # 平板、手機、筆電都可以用樹莓派 IP 連入
# 手機用 Cloudflare／localhost.run 公開網址（https）連入時，允許網頁上的按鈕送出 POST
CSRF_TRUSTED_ORIGINS = ['https://*.trycloudflare.com', 'https://*.lhr.life', 'https://*.localhost.run']

INSTALLED_APPS = [
    'django.contrib.staticfiles',
    'devices',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'webmonitor.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {'context_processors': ['django.template.context_processors.request']},
    },
]

WSGI_APPLICATION = 'webmonitor.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

LANGUAGE_CODE = 'zh-hant'
TIME_ZONE = 'Asia/Taipei'
USE_I18N = True
USE_TZ = True

# Bootstrap、jQuery、Chart.js 放在 public/vendor/（樹莓派沒有外網時網頁也能正常顯示）
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'public']

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
