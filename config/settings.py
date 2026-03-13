"""
Configurações da aplicação.

Carrega tudo do .env e expõe como constantes tipadas.
Prefiro centralizar aqui do que ficar espalhando os.getenv pelo código.
"""

import os
from dotenv import load_dotenv

load_dotenv()


# -- Banco de dados --

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", 5432))
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")

# DSN montado pra facilitar na hora de conectar
DB_DSN = f"host={DB_HOST} port={DB_PORT} dbname={DB_NAME} user={DB_USER} password={DB_PASSWORD}"


# -- Thresholds de monitoramento --

# queries acima disso viram log de slow query
SLOW_QUERY_THRESHOLD = float(os.getenv("SLOW_QUERY_THRESHOLD", 2.0))

# alerta se conexões ativas chegarem nesse número
MAX_CONNECTIONS_ALERT = int(os.getenv("MAX_CONNECTIONS_ALERT", 80))

# quantos % de cache hit é aceitável (abaixo disso gera alerta)
MIN_CACHE_HIT_RATIO = float(os.getenv("MIN_CACHE_HIT_RATIO", 0.95))


# -- Agendamento --

COLLECTION_INTERVAL = int(os.getenv("COLLECTION_INTERVAL", 60))

# intervalo maior pra coleta de tamanho de tabelas (não precisa ser tão frequente)
TABLE_SIZE_INTERVAL = int(os.getenv("TABLE_SIZE_INTERVAL", 600))


# -- Retenção de logs --

LOG_RETENTION_DAYS = int(os.getenv("LOG_RETENTION_DAYS", 30))


# -- Alertas por e-mail --

SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
ALERT_EMAIL_FROM = os.getenv("ALERT_EMAIL_FROM", "")
ALERT_EMAIL_TO = os.getenv("ALERT_EMAIL_TO", "")

EMAIL_ALERTS_ENABLED = bool(SMTP_HOST and ALERT_EMAIL_TO)


# -- Logging --

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")


def validate():
    """Valida se as configurações mínimas estão presentes."""
    required = {"DB_NAME": DB_NAME, "DB_USER": DB_USER, "DB_PASSWORD": DB_PASSWORD}
    missing = [k for k, v in required.items() if not v]
    if missing:
        raise EnvironmentError(
            f"Variáveis de ambiente obrigatórias não configuradas: {', '.join(missing)}\n"
            "Verifique seu arquivo .env"
        )
