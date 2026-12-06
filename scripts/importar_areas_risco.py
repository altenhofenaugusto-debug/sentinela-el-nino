import re

import geopandas as gpd
from shapely import force_2d, make_valid

from scripts.baixar_dados import DADOS
from scripts.importar_leituras import normalizar

FONTE_SGB = "Serviço Geológico do Brasil · Setorização de Risco Geológico"
FONTE_SIMULADA = "Equipe 8 · Área demonstrativa"


def tipos_sgb(registro):
    campos = [valor for chave, valor in registro.items() if chave.startswith(("tipolo_", "cobrade_"))]
    texto = " ".join(normalizar(valor) for valor in campos)
    codigos = set()
    for chave, bruto in registro.items():
        if chave.startswith("cobrade_"):
            codigo = str(bruto).strip()
            if re.fullmatch(r"\d{5}\.0+", codigo):
                codigo = codigo.split(".")[0]
            codigos.add(re.sub(r"\D", "", codigo))
    tipos = set()
    if re.search(r"INUNDA|ENCHENTE|ENXURRADA", texto) or codigos & {"12100", "12200"}:
        tipos.add("inundacao")
    if re.search(r"DESLIZ|ESCORREGA", texto) or any(c.startswith("1132") for c in codigos):
        tipos.add("deslizamento")
    return tipos


def texto_util(valor):
    return str(valor).strip() if valor is not None and str(valor).strip().lower() not in {"", "nan", "<na>"} else ""


def importar_areas(conn, simuladas=False):
    origem = DADOS / ("areas_risco/simuladas.geojson" if simuladas else "areas_risco/sgb_sc.geojson")
    fonte = FONTE_SIMULADA if simuladas else FONTE_SGB
    dados = gpd.read_file(origem, engine="pyogrio")
    if dados.crs is None:
        raise ValueError("O arquivo das áreas de risco precisa ter um CRS declarado")
    print(f"Áreas de risco de origem: {dados.crs.to_string()}")
    dados = dados.to_crs(4674)
    registros = []
    ignorados = 0
    for linha in dados.to_dict("records"):
        geom = linha["geometry"]
        if simuladas:
            tipos = {linha["tipo"]} & {"inundacao", "deslizamento"}
        else:
            if normalizar(linha.get("uf")) != "SC":
                ignorados += 1
                continue
            tipos = tipos_sgb(linha)
        if not tipos or geom is None or geom.is_empty:
            ignorados += 1
            continue
        setor_original = texto_util(linha.get("num_setor"))
        identificador = linha.get("objectid", linha.get("OBJECTID", linha.get("id")))
        if not texto_util(identificador):
            raise ValueError("Setor sem identificador de origem")
        setor = f"{setor_original} · {identificador}" if setor_original else str(identificador)
        nome = texto_util(linha.get("nome")) or texto_util(linha.get("local")) or f"Setor {setor}"
        wkb = make_valid(force_2d(geom)).wkb
        registros.extend((setor, nome, tipo, wkb) for tipo in sorted(tipos))
    if not registros:
        raise ValueError("Sem setores com tipologia ou geometria utilizável")
    conn.execute("""
        CREATE TEMP TABLE setores_importados (setor text, nome text, tipo text, wkb bytea) ON COMMIT DROP
    """)
    with conn.cursor().copy("COPY setores_importados FROM STDIN") as copia:
        for registro in registros:
            copia.write_row(registro)
    resultado = conn.execute("""
        WITH setores AS (
            SELECT s.*, ST_CollectionExtract(ST_GeomFromWKB(s.wkb, 4674), 3) AS geom
            FROM setores_importados s
        ), partes AS (
            SELECT s.setor, s.nome, s.tipo, m.codigo_ibge, p.path::text AS parte, p.geom
            FROM setores s JOIN municipios m ON ST_Intersects(s.geom, m.geom)
            CROSS JOIN LATERAL ST_Dump(ST_CollectionExtract(ST_Intersection(s.geom, m.geom), 3)) p
            WHERE NOT ST_IsEmpty(p.geom) AND ST_Area(p.geom) > 0
        ), escritas AS (
            INSERT INTO areas_de_risco (codigo_ibge, setor, parte, nome, tipo, geom, fonte, simulada)
            SELECT codigo_ibge, setor, parte, nome, tipo, geom, %s, %s
            FROM partes
            ON CONFLICT (fonte, setor, parte, tipo, codigo_ibge) DO UPDATE
                SET nome = excluded.nome, geom = excluded.geom, simulada = excluded.simulada
            RETURNING id
        ), removidas AS (
            DELETE FROM areas_de_risco a WHERE a.fonte = %s
            AND EXISTS (SELECT 1 FROM escritas)
            AND NOT EXISTS (
                SELECT 1 FROM partes p WHERE (p.codigo_ibge, p.setor, p.parte, p.tipo) =
                    (a.codigo_ibge, a.setor, a.parte, a.tipo)
            )
        )
        SELECT (SELECT count(*) FROM escritas) AS partes,
               (SELECT count(*) FROM setores s WHERE NOT EXISTS (
                   SELECT 1 FROM partes p WHERE (p.setor, p.tipo) = (s.setor, s.tipo)
               )) AS sem_municipio
    """, (fonte, simuladas, fonte)).fetchone()
    if resultado["partes"] == 0:
        raise ValueError("Nenhum setor gerou polígonos dentro da malha catarinense")
    return ignorados, resultado["sem_municipio"]
