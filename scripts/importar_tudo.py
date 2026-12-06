"""Cria o banco exclusivo, prepara PostGIS e carrega as fontes locais em uma transação."""

import argparse
import sys

import psycopg
from psycopg import sql

from backend.config import NOME_BANCO, RAIZ, configuracao_banco
from backend.database import conectar
from scripts.baixar_dados import DADOS, csv_catarinenses
from scripts.importar_areas_risco import importar_areas
from scripts.importar_estacoes import importar_estacao
from scripts.importar_leituras import importar_leituras, interpretar_csv
from scripts.importar_municipios import importar_municipios


def preparar_banco():
    if configuracao_banco()["dbname"] != NOME_BANCO:
        raise ValueError(f"Para importar dados, configure DB_NAME={NOME_BANCO}")
    with conectar(dbname="postgres", autocommit=True) as admin:
        existe_postgis = admin.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'postgis'").fetchone()
        if not existe_postgis:
            raise ValueError("PostGIS ausente nesta instalação. Consulte a instalação de PostGIS no README.md.")
        try:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(NOME_BANCO)))
        except psycopg.errors.DuplicateDatabase:
            pass
    with conectar() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(4674, 2023)")
        for arquivo in ("schema.sql", "operacoes.sql"):
            conn.execute((RAIZ / "database" / arquivo).read_text(encoding="utf-8"))


def relatorio(conn):
    resumo = conn.execute("""
        SELECT d.*, (SELECT count(*) FROM leituras) AS leituras, PostGIS_Version() AS postgis
        FROM disponibilidade d
    """).fetchone()
    print("Registros no banco:")
    for chave, valor in resumo.items():
        print(f"  {chave}: {valor}")
    return resumo


def carregar(simuladas):
    preparar_banco()
    with conectar() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(4674, 2023)")
        importar_municipios(conn)
        total_arquivos = rejeitadas = invalidas = 0
        for nome, arquivo in csv_catarinenses(DADOS / "inmet/2023.zip"):
            try:
                meta, leituras, descartes, invalidos = interpretar_csv(arquivo.read())
                importar_estacao(conn, meta)
                importar_leituras(conn, leituras)
            except (KeyError, ValueError, psycopg.Error) as erro:
                raise ValueError(f"{nome}: {erro}") from erro
            total_arquivos += 1
            rejeitadas += descartes
            invalidas += invalidos
            print(f"{meta['codigo']} · {meta['nome']}: {len(leituras)} horas, {descartes} rejeitadas, "
                  f"{invalidos} valores inválidos", flush=True)
        if total_arquivos == 0:
            raise ValueError("O ZIP do INMET não contém CSVs catarinenses")
        if conn.execute("SELECT count(*) AS n FROM leituras").fetchone()["n"] == 0:
            raise ValueError("Nenhuma leitura horária foi importada")
        ignorados, sem_municipio = importar_areas(conn, simuladas)
        conn.execute("ANALYZE municipios, estacoes, leituras, areas_de_risco")
        relatorio(conn)
        print(f"Arquivos INMET: {total_arquivos}; leituras rejeitadas: {rejeitadas}; "
              f"medidas inválidas convertidas em NULL: {invalidas}; setores ignorados: {ignorados}; "
              f"setores/tipo sem interseção com município: {sem_municipio}; erros: 0.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--preparar", action="store_true", help="Cria banco, extensão, tabelas e operações")
    modo.add_argument("--verificar", action="store_true", help="Consulta o banco e confere se os dados estão presentes")
    modo.add_argument("--simuladas", action="store_true", help="Usa o arquivo demonstrativo fornecido pela equipe")
    args = parser.parse_args()
    try:
        if args.verificar:
            with conectar() as conn:
                resumo = relatorio(conn)
                if resumo["municipios"] != 295 or not all(resumo[c] for c in ("estacoes", "leituras", "areas_de_risco")):
                    raise ValueError("Importação incompleta. Execute python -m scripts.importar_tudo")
        elif args.preparar:
            preparar_banco()
            print("Banco e PostGIS preparados.")
        else:
            carregar(args.simuladas)
    except (OSError, ValueError, KeyError, psycopg.Error) as erro:
        print(f"Falha: {erro}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
