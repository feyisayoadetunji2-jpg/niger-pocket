import os
from pathlib import Path
from dotenv import load_dotenv
BASE_DIR=Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR/".env")
SECRET_KEY=os.getenv("DJANGO_SECRET_KEY","unsafe-dev-key")
DEBUG=os.getenv("DEBUG","False").lower()=="true"
ALLOWED_HOSTS=os.getenv("ALLOWED_HOSTS","127.0.0.1,localhost").split(",")
INSTALLED_APPS=["django.contrib.contenttypes","django.contrib.staticfiles","rest_framework","corsheaders","api"]
MIDDLEWARE=["django.middleware.security.SecurityMiddleware","corsheaders.middleware.CorsMiddleware","django.middleware.common.CommonMiddleware"]
ROOT_URLCONF="config.urls"
WSGI_APPLICATION="config.wsgi.application"
DATABASES={"default":{"ENGINE":"django.db.backends.sqlite3","NAME":BASE_DIR/"db.sqlite3"}}
USE_TZ=True
TIME_ZONE="Africa/Lagos"
CORS_ALLOWED_ORIGINS=os.getenv("CORS_ALLOWED_ORIGINS","http://127.0.0.1:5500").split(",")
REST_FRAMEWORK={"DEFAULT_AUTHENTICATION_CLASSES":[],"DEFAULT_PERMISSION_CLASSES":["rest_framework.permissions.AllowAny"]}
