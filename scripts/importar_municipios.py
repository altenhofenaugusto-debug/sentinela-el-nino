import json

import geopandas as gpd
from shapely import force_2d, make_valid
from shapely.geometry import MultiPolygon

from scripts.baixar_dados import DADOS


def poligonos(geom):
    if geom.is_empty:
        return
    if geom.geom_type == "Polygon":
        yield geom
    elif geom.geom_type in {"MultiPolygon", "GeometryCollection"}:
        for parte in geom.geoms:
            yield from poligonos(parte)


def municipios_locais():
    dados = json.loads((DADOS / "ibge/populacao_2022.json").read_bytes())
    populacoes = {}
    for item in dados:
        if item.get("D2C") == "93" and item.get("D3C") == "2022":
            codigo = int(item["D1C"])
            if codigo in populacoes:
                raise ValueError(f"População repetida para {codigo}")
            populacoes[codigo] = int(item["V"])

    malha = gpd.read_file(DADOS / "ibge/SC_Municipios_2022.zip")
    if malha.crs is None:
        raise ValueError("A malha do IBGE precisa ter um CRS declarado")
    print(f"Malha municipal de origem: {malha.crs.to_string()}")
    malha = malha.to_crs(4674)
    malha["CD_MUN"] = malha["CD_MUN"].astype(int)
    if len(malha) != 295 or len(populacoes) != 295 or set(malha["CD_MUN"]) != set(populacoes):
        raise ValueError("A malha e o Censo devem conter os mesmos 295 códigos IBGE")
    registros = []
    for linha in malha.itertuples():
        geom = MultiPolygon(list(poligonos(make_valid(force_2d(linha.geometry)))))
        if geom.is_empty or not geom.is_valid:
            raise ValueError(f"Geometria municipal inválida: {linha.CD_MUN}")
        registros.append((linha.CD_MUN, linha.NM_MUN, populacoes[linha.CD_MUN], geom.wkb))
    return registros


def importar_municipios(conn):
    with conn.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO municipios (codigo_ibge, nome, populacao, geom)
            VALUES (%s, %s, %s, ST_GeomFromWKB(%s, 4674))
            ON CONFLICT (codigo_ibge) DO UPDATE SET
                nome = excluded.nome, populacao = excluded.populacao, geom = excluded.geom
        """, municipios_locais())
