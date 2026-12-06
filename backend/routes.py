from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import AwareDatetime, BaseModel

from backend.database import conectar

api = APIRouter(prefix="/api")
Codigo = Annotated[str, Path(pattern=r"^[A-Z][0-9]{3}$")]
Nivel = Literal["normal", "atencao", "alerta", "dados_insuficientes"]


class Geracao(BaseModel):
    referencia: AwareDatetime


def faixa_referencia(conn, referencia):
    faixa = conn.execute("SELECT inicio, fim FROM disponibilidade").fetchone()
    if faixa["inicio"] is None:
        raise HTTPException(409, "Ainda não há leituras importadas.")
    if not faixa["inicio"] <= referencia <= faixa["fim"]:
        raise HTTPException(422, "A referência está fora do intervalo de leituras importadas.")


def geojson(registros):
    feicoes = []
    for registro in registros:
        propriedades = dict(registro)
        geometria = propriedades.pop("geometria")
        feicoes.append({"type": "Feature", "geometry": geometria, "properties": propriedades})
    return {"type": "FeatureCollection", "features": feicoes}


@api.get("/health", tags=["Dados"])
def saude():
    with conectar() as conn:
        return conn.execute("SELECT 'ok' AS status, PostGIS_Version() AS postgis").fetchone()


@api.get("/dados/disponibilidade", tags=["Dados"])
def disponibilidade():
    with conectar() as conn:
        dados = conn.execute("SELECT * FROM disponibilidade").fetchone()
        referencias = conn.execute("SELECT * FROM referencias_demonstracao").fetchall()
        criterios = conn.execute("SELECT * FROM criterios_alerta").fetchone()
    inicial = max(referencias, key=lambda item: (
        item["municipios_com_areas"], item["municipios_em_alerta"], item["chuva_72h"]
    ))["data_hora"] if referencias else dados["fim"]
    return {**dados, "referencia_inicial": inicial, "referencias_demonstracao": referencias, "criterios": criterios}


@api.get("/estacoes", tags=["Estações"])
def estacoes():
    with conectar() as conn:
        return geojson(conn.execute("SELECT * FROM estacoes_mapa ORDER BY codigo").fetchall())


@api.get("/estacoes/raio", tags=["Estações"])
def raio(
    latitude: Annotated[float, Query(ge=-90, le=90)],
    longitude: Annotated[float, Query(ge=-180, le=180)],
    raio_km: Annotated[float, Query(gt=0, le=1000)] = 50,
):
    with conectar() as conn:
        return conn.execute("SELECT * FROM estacoes_no_raio(%s, %s, %s) ORDER BY distancia_m, codigo",
                            (latitude, longitude, raio_km)).fetchall()


@api.get("/estacoes/{codigo}/leituras", tags=["Estações"])
def leituras(
    codigo: Codigo, inicio: AwareDatetime, fim: AwareDatetime,
    limite: Annotated[int, Query(ge=1, le=240)] = 24,
    antes_de: AwareDatetime | None = None,
):
    if inicio > fim or fim - inicio > timedelta(days=366):
        raise HTTPException(422, "Selecione um intervalo válido de até 366 dias.")
    with conectar() as conn:
        if not conn.execute("SELECT 1 FROM estacoes WHERE codigo = %s", (codigo,)).fetchone():
            raise HTTPException(404, "Estação não encontrada.")
        registros = conn.execute("""
            SELECT data_hora, temperatura, umidade, chuva_mm, velocidade_vento, pressao
            FROM leituras
            WHERE codigo_estacao = %s AND data_hora BETWEEN %s AND %s
              AND (%s::timestamptz IS NULL OR data_hora < %s)
            ORDER BY data_hora DESC LIMIT %s
        """, (codigo, inicio, fim, antes_de, antes_de, limite + 1)).fetchall()
    pagina = registros[:limite]
    return {"leituras": pagina, "proxima_pagina_antes_de": pagina[-1]["data_hora"] if len(registros) > limite else None}


@api.get("/municipios", tags=["Municípios"])
def municipios():
    with conectar() as conn:
        return geojson(conn.execute("SELECT * FROM municipios_mapa ORDER BY codigo_ibge").fetchall())


@api.get("/municipios/estacoes-proximas", tags=["Municípios"])
def estacoes_proximas(referencia: AwareDatetime):
    with conectar() as conn:
        faixa_referencia(conn, referencia)
        return conn.execute("SELECT * FROM classificar_municipios(%s) ORDER BY municipio", (referencia,)).fetchall()


@api.get("/precipitacao/acumulada", tags=["Precipitação"])
def acumulada(referencia: AwareDatetime):
    with conectar() as conn:
        faixa_referencia(conn, referencia)
        return conn.execute("SELECT * FROM chuva_acumulada(%s) ORDER BY codigo", (referencia,)).fetchall()


@api.get("/precipitacao/ranking", tags=["Precipitação"])
def ranking(referencia: AwareDatetime, horas: int = 72):
    if horas not in (24, 72):
        raise HTTPException(422, "Escolha uma janela de 24 ou 72 horas.")
    with conectar() as conn:
        faixa_referencia(conn, referencia)
        return conn.execute("""
            SELECT * FROM ranking_chuva(%s, %s)
            ORDER BY posicao NULLS LAST, parcial_mm DESC NULLS LAST, codigo
        """, (referencia, horas)).fetchall()


@api.post("/alertas/gerar", tags=["Alertas"])
def gerar(pedido: Geracao):
    with conectar() as conn:
        faixa_referencia(conn, pedido.referencia)
        quantidade = conn.execute("SELECT gerar_alertas(%s) AS quantidade", (pedido.referencia,)).fetchone()
        return {"referencia": pedido.referencia, **quantidade}


@api.get("/alertas", tags=["Alertas"])
def alertas(referencia: AwareDatetime, nivel: Nivel | None = None):
    with conectar() as conn:
        faixa_referencia(conn, referencia)
        return conn.execute("""
            SELECT a.*, m.nome AS municipio, m.populacao, e.nome AS estacao
            FROM alertas a JOIN municipios m USING (codigo_ibge)
            LEFT JOIN estacoes e ON e.codigo = a.codigo_estacao
            WHERE a.data_hora_referencia = %s AND (%s::text IS NULL OR a.nivel = %s)
            ORDER BY CASE a.nivel WHEN 'alerta' THEN 1 WHEN 'atencao' THEN 2
                                  WHEN 'normal' THEN 3 ELSE 4 END,
                     a.chuva_acumulada_24h DESC NULLS LAST, m.nome
        """, (referencia, nivel, nivel)).fetchall()


@api.get("/areas-de-risco", tags=["Áreas de risco"])
def areas():
    with conectar() as conn:
        return geojson(conn.execute("""
            SELECT a.id, a.codigo_ibge, a.setor, a.nome, a.tipo, a.fonte, a.simulada,
                   m.nome AS municipio, m.populacao, ST_AsGeoJSON(ST_Transform(a.geom, 4326), 7)::jsonb AS geometria
            FROM areas_de_risco a JOIN municipios m USING (codigo_ibge)
            ORDER BY a.id
        """).fetchall())


@api.get("/areas-de-risco/em-alerta", tags=["Áreas de risco"])
def areas_em_alerta(referencia: AwareDatetime):
    with conectar() as conn:
        faixa_referencia(conn, referencia)
        return geojson(conn.execute("""
            SELECT id, codigo_ibge, municipio, populacao, setor, nome, tipo, fonte, simulada,
                   codigo_estacao, estacao, nivel, chuva_acumulada_24h, chuva_acumulada_72h,
                   ST_AsGeoJSON(ST_Transform(geom, 4326), 7)::jsonb AS geometria
            FROM areas_em_alerta(%s)
            ORDER BY municipio, nome, id
        """, (referencia,)).fetchall())


@api.get("/dashboard/resumo", tags=["Dados"])
def resumo(referencia: AwareDatetime):
    with conectar() as conn:
        faixa_referencia(conn, referencia)
        return conn.execute("SELECT * FROM indicadores(%s)", (referencia,)).fetchone()
