from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient
from psycopg import sql

from backend import routes
from backend.config import NOME_BANCO, RAIZ, configuracao_banco
from backend.database import conectar
from backend.main import app
from scripts.importar_leituras import importar_leituras

REFERENCIA = datetime(2023, 10, 8, 15, tzinfo=timezone.utc)


@pytest.fixture
def base_teste():
    if configuracao_banco()["dbname"] != NOME_BANCO:
        pytest.skip(f"Configure o banco exclusivo {NOME_BANCO} antes de testar.")
    try:
        conn = conectar()
    except psycopg.OperationalError:
        pytest.skip("Banco do projeto indisponível. Execute a preparação com PostGIS.")
    try:
        if not conn.execute("SELECT 1 FROM pg_extension WHERE extname = 'postgis'").fetchone():
            pytest.skip("PostGIS ausente no banco do projeto.")
        temporario = sql.Identifier(f"teste_{uuid4().hex}")
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(temporario))
        conn.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(temporario))
        for arquivo in ("schema.sql", "operacoes.sql"):
            conn.execute((RAIZ / "database" / arquivo).read_text(encoding="utf-8"))
        yield conn
    finally:
        conn.rollback()
        conn.close()


@pytest.fixture
def carga(base_teste):
    conn = base_teste
    for i in range(1, 5):
        codigo = 4200000 + i
        lon = -51 + i / 2
        conn.execute("""
            INSERT INTO municipios VALUES (%s, %s, %s, ST_Multi(ST_MakeEnvelope(%s,-27.1,%s,-26.9,4674)))
        """, (codigo, f"Município {i}", i * 1000, lon - .1, lon + .1))
        conn.execute("""
            INSERT INTO estacoes VALUES (%s, %s, %s, 250, ST_SetSRID(ST_MakePoint(%s,-27),4674))
        """, (f"A00{i}", f"Estação {i}", codigo, lon))
        registros = []
        for atraso in range(74):
            chuva = 0
            if atraso == 0:
                chuva = (0, 50, 100, None)[i - 1]
            if atraso == 24 and i == 3:
                chuva = 8
            if atraso == 72:
                chuva = 200
            registros.append((f"A00{i}", REFERENCIA - timedelta(hours=atraso), 20, 60, chuva, 0, 1000))
        registros.append((f"A00{i}", REFERENCIA + timedelta(hours=1), 20, 60, 200, 0, 1000))
        importar_leituras(conn, registros)
        importar_leituras(conn, registros[:1])
    for i in range(2):
        deslocamento = i * .01
        conn.execute("""
            INSERT INTO areas_de_risco (codigo_ibge, setor, parte, nome, tipo, geom, fonte, simulada)
            VALUES (4200003, %s, '{}', %s, 'inundacao', ST_MakeEnvelope(%s,-27.01,%s,-26.99,4674), 'Teste', true)
        """, (f"T{i}", f"Setor {i}", -49.52 + deslocamento, -49.50 + deslocamento))
    return conn


def test_conexao_postgresql():
    try:
        with conectar(dbname="postgres") as conn:
            assert conn.execute("SELECT current_setting('server_version') AS v").fetchone()["v"]
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL local indisponível ou conexão sem credenciais válidas.")


def test_postgis_e_geometrias(carga):
    assert carga.execute("SELECT PostGIS_Version() AS v").fetchone()["v"]
    assert carga.execute("SELECT ST_SRID(geom) AS srid FROM municipios LIMIT 1").fetchone()["srid"] == 4674
    assert carga.execute("SELECT geometria->>'type' AS tipo FROM municipios_mapa LIMIT 1").fetchone()["tipo"] == "MultiPolygon"
    assert carga.execute("SELECT ST_SRID(geom) AS srid FROM estacoes LIMIT 1").fetchone()["srid"] == 4674


def test_acumulados_cobertura_e_intervalo(carga):
    dados = {
        l["codigo"]: l for l in carga.execute("SELECT * FROM chuva_acumulada(%s)", (REFERENCIA,)).fetchall()
    }
    assert dados["A001"]["chuva_acumulada_72h"] == 0
    assert dados["A003"]["chuva_acumulada_24h"] == 100
    assert dados["A003"]["chuva_acumulada_72h"] == 108
    assert dados["A003"]["validas_24h"] == 24
    assert dados["A003"]["validas_72h"] == 72
    assert dados["A004"]["validas_24h"] == 23
    assert dados["A004"]["validas_72h"] == 71
    assert dados["A004"]["chuva_acumulada_24h"] is None
    assert dados["A004"]["chuva_acumulada_72h"] is None
    assert dados["A004"]["parcial_24h"] == 0

    ref_fracionada = REFERENCIA + timedelta(minutes=30)
    dados = carga.execute("SELECT * FROM chuva_acumulada(%s) WHERE codigo='A003'", (ref_fracionada,)).fetchone()
    assert dados["chuva_acumulada_72h"] == 108
    assert dados["chuva_acumulada_24h"] == 100


def test_unicidade_das_leituras(carga):
    assert carga.execute("SELECT count(*) AS n FROM leituras").fetchone()["n"] == 4 * 75
    indices = carga.execute("""
        SELECT indexdef FROM pg_indexes
        WHERE schemaname = current_schema() AND tablename = 'leituras'
    """).fetchall()
    assert sum("(codigo_estacao, data_hora)" in i["indexdef"] for i in indices) == 1


def test_classificacao_e_estacao_mais_proxima(carga):
    linhas = carga.execute("SELECT * FROM classificar_municipios(%s) ORDER BY codigo_ibge", (REFERENCIA,)).fetchall()
    assert [r["codigo_estacao"] for r in linhas] == ["A001", "A002", "A003", "A004"]
    assert [r["nivel"] for r in linhas] == ["normal", "atencao", "alerta", "dados_insuficientes"]
    assert all(0 <= r["distancia_estacao_km"] < 1 for r in linhas)


def test_raio_e_distancia(carga):
    linhas = carga.execute("SELECT * FROM estacoes_no_raio(-27,-49.5,50) ORDER BY distancia_m, codigo").fetchall()
    assert {r["codigo"] for r in linhas} == {"A002", "A003", "A004"}
    assert linhas[0]["codigo"] == "A003"
    assert linhas[0]["distancia_m"] < 1
    assert all(0 <= r["distancia_m"] <= 50000 for r in linhas)
    assert carga.execute("SELECT * FROM estacoes_no_raio(-10,-30,50)").fetchall() == []


def test_persistencia_areas_e_populacoes(carga):
    for _ in range(2):
        assert carga.execute("SELECT gerar_alertas(%s) AS n", (REFERENCIA,)).fetchone()["n"] == 4
    assert carga.execute("SELECT count(*) AS n FROM alertas").fetchone()["n"] == 4
    assert carga.execute("SELECT count(*) AS n FROM areas_em_alerta(%s)", (REFERENCIA,)).fetchone()["n"] == 2
    resumo = carga.execute("SELECT * FROM indicadores(%s)", (REFERENCIA,)).fetchone()
    assert resumo["populacao_com_areas"] == resumo["populacao_em_alerta"] == 3000


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_endpoints(carga, monkeypatch):
    monkeypatch.setattr(routes, "conectar", lambda: nullcontext(carga))
    referencia = REFERENCIA.isoformat()
    q = {"referencia": referencia}
    inicio = (REFERENCIA - timedelta(days=1)).isoformat()
    periodo = {"inicio": inicio, "fim": referencia, "limite": 1}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://teste") as cliente:
        async def get(caminho, params=None):
            resposta = await cliente.get(caminho, params=params)
            resposta.raise_for_status()
            return resposta.json()

        assert (await get("/api/health"))["status"] == "ok"
        assert (await get("/api/dados/disponibilidade"))["municipios"] == 4
        assert len((await get("/api/municipios"))["features"]) == 4
        assert len((await get("/api/estacoes"))["features"]) == 4
        assert len(await get("/api/municipios/estacoes-proximas", q)) == 4
        assert len(await get("/api/precipitacao/acumulada", q)) == 4
        assert (await get("/api/precipitacao/ranking", {**q, "horas": 72}))[0]["codigo"] == "A003"
        resposta = await cliente.post("/api/alertas/gerar", json=q)
        assert resposta.json()["quantidade"] == 4
        assert (await get("/api/alertas", {**q, "nivel": "alerta"}))[0]["codigo_estacao"] == "A003"
        assert (await get("/api/dashboard/resumo", q))["populacao_com_areas"] == 3000
        assert (await get("/api/estacoes/raio", {"latitude": -27, "longitude": -49.5}))[0]["codigo"] == "A003"
        assert len((await get("/api/areas-de-risco"))["features"]) == 2
        assert len((await get("/api/areas-de-risco/em-alerta", q))["features"]) == 2
        primeira = await get("/api/estacoes/A003/leituras", periodo)
        assert float(primeira["leituras"][0]["chuva_mm"]) == 100
        segunda = await get("/api/estacoes/A003/leituras", {
            **periodo, "antes_de": primeira["proxima_pagina_antes_de"],
        })
        assert segunda["leituras"][0]["data_hora"] != primeira["leituras"][0]["data_hora"]
        assert (await cliente.get("/api/estacoes/A999/leituras", params=periodo)).status_code == 404
        assert (await cliente.get("/api/estacoes/raio", params={"latitude": -91, "longitude": 0})).status_code == 422
        assert (await cliente.get("/api/precipitacao/ranking", params={**q, "horas": 36})).status_code == 422
        assert (await cliente.post("/api/alertas/gerar", json={"referencia": "2023-10-08T11:00:00"})).status_code == 422
        assert (await cliente.post("/api/alertas/gerar", json={"referencia": "2022-01-01T00:00:00Z"})).status_code == 422
