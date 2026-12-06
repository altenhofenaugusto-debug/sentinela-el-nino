import os
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
FUSO = ZoneInfo("America/Sao_Paulo")
NOME_BANCO = "sentinela_el_nino"
load_dotenv(RAIZ / ".env")


def configuracao_banco():
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", "5432")),
        "dbname": os.getenv("DB_NAME", NOME_BANCO),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", ""),
        "connect_timeout": 5,
        "application_name": "sentinela_el_nino",
        "options": "-c timezone=America/Sao_Paulo",
    }
