"""Configuración de FinMicro.

Todo lo que varía entre ambientes se lee de variables de entorno (.env).
Sin DB_ENGINE se usa SQLite; con DB_ENGINE=postgresql, PostgreSQL.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

def _env_bool(nombre, por_defecto=False):
    return os.environ.get(nombre, str(por_defecto)).strip().lower() in ("1", "true", "yes", "si", "sí")


# La clave por defecto es solo para desarrollo.
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-clave-de-desarrollo-mish",
)
DEBUG = _env_bool("DJANGO_DEBUG", True)

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

if not DEBUG:
    # Seguridad de producción; DJANGO_HTTPS=False permite probar sin certificado.
    _https = _env_bool("DJANGO_HTTPS", True)
    SECURE_SSL_REDIRECT = _https
    SESSION_COOKIE_SECURE = _https
    CSRF_COOKIE_SECURE = _https
    if _https:
        # Nginx termina TLS y envía X-Forwarded-Proto.
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
        SECURE_HSTS_SECONDS = 60 * 60 * 24 * 7
        SECURE_HSTS_INCLUDE_SUBDOMAINS = True

# HSTS preload queda pendiente hasta definir el dominio definitivo.
SILENCED_SYSTEM_CHECKS = ["security.W021"]

CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()
]


INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    "core",
    "accounts",
    "subscriptions",
    "finances",
    "taxes",
    "projections"
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # Archivos estáticos con DEBUG=False.
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # request.negocio y request.rol_negocio
    'accounts.negocio.NegocioActivoMiddleware',
    # Aceptación de términos vigentes (RF-29)
    'accounts.legal.ConsentimientoMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'finmicroaw.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / "templates"],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                "core.context_processors.datos_de_cuenta",
            ],
        },
    },
]

WSGI_APPLICATION = 'finmicroaw.wsgi.application'

# Usuarios

AUTH_USER_MODEL = "accounts.Usuario"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "finances:dashboard"
LOGOUT_REDIRECT_URL = "core:home"

# Correo: consola por defecto; SMTP (por ejemplo, Amazon SES) en producción.
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = _env_bool("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "FinMicro <no-responder@finmicro.cl>")


# Base de datos
if os.environ.get("DB_ENGINE") == "postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("DB_NAME", "finmicro"),
            "USER": os.environ.get("DB_USER", "finmicro"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "localhost"),
            "PORT": os.environ.get("DB_PORT", "5432"),
            # Conexiones persistentes con verificación previa.
            "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")),
            "CONN_HEALTH_CHECKS": True,
            "OPTIONS": {
                # "require" en RDS.
                "sslmode": os.environ.get("DB_SSLMODE", "prefer"),
            },
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            # En Docker, ruta dentro del volumen de datos.
            "NAME": os.environ.get("SQLITE_PATH", BASE_DIR / "db.sqlite3"),
        }
    }
 
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Contraseñas

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Localización

LANGUAGE_CODE = 'es-cl'

TIME_ZONE = 'America/Santiago'

USE_I18N = True

USE_TZ = True

# Separador de miles con punto.
FORMAT_MODULE_PATH = ["finmicroaw.formats"]


# Archivos estáticos

STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Caché local por proceso; con varios servidores convendría Redis.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}
 
# Mensajes: clases CSS de static/css/styles.css
from django.contrib.messages import constants as message_constants  # noqa: E402
 
MESSAGE_TAGS = {
    message_constants.DEBUG: "aviso-debug",
    message_constants.INFO: "aviso-info",
    message_constants.SUCCESS: "aviso-exito",
    message_constants.WARNING: "aviso-alerta",
    message_constants.ERROR: "aviso-error",
}
 
# Pasarelas de pago; sin credenciales se usa el modo simulado.
PAGOS_MODO_SIMULADO = _env_bool("PAGOS_MODO_SIMULADO", True)
KHIPU_API_KEY = os.environ.get("KHIPU_API_KEY", "")
FLOW_API_KEY = os.environ.get("FLOW_API_KEY", "")
FLOW_SECRET_KEY = os.environ.get("FLOW_SECRET_KEY", "")
FLOW_API_URL = os.environ.get("FLOW_API_URL", "https://sandbox.flow.cl/api")

# Asistente financiero (RF-37); se desactiva sin clave.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ASISTENTE_PREGUNTAS_POR_DIA = int(os.environ.get("ASISTENTE_PREGUNTAS_POR_DIA", "20"))