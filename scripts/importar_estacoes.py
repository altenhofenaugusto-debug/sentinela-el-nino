from scripts.importar_leituras import numero


def importar_estacao(conn, metadados):
    codigo, nome = metadados["codigo"], metadados["nome"]
    latitude = numero(metadados["latitude"], -90, 90)
    longitude = numero(metadados["longitude"], -180, 180)
    altitude = numero(metadados.get("altitude"), -500, 5000)
    if latitude is None or longitude is None:
        raise ValueError(f"Coordenadas inválidas da estação {codigo}")
    resultado = conn.execute("""
        WITH ponto AS (
            SELECT ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 4674) AS geom
        ), municipio AS (
            SELECT m.codigo_ibge
            FROM municipios m CROSS JOIN ponto p
            WHERE ST_Covers(m.geom, p.geom)
            ORDER BY ST_Contains(m.geom, p.geom) DESC, m.codigo_ibge
            LIMIT 1
        )
        INSERT INTO estacoes (codigo, nome, codigo_ibge, altitude, geom)
        SELECT %s, %s, m.codigo_ibge, %s, p.geom FROM municipio m CROSS JOIN ponto p
        ON CONFLICT (codigo) DO UPDATE SET nome = excluded.nome, codigo_ibge = excluded.codigo_ibge,
            altitude = excluded.altitude, geom = excluded.geom
        RETURNING codigo
    """, (longitude, latitude, codigo, nome, altitude)).fetchone()
    if not resultado:
        raise ValueError(f"A posição de {codigo} ({nome}) está fora dos municípios da malha")
