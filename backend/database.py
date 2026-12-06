import psycopg
from psycopg.rows import dict_row

from backend.config import configuracao_banco


def conectar(**opcoes):
    return psycopg.connect(**(configuracao_banco() | opcoes), row_factory=dict_row)
