-- Regras acadêmicas em um único lugar, consultáveis pela API e no pgAdmin.
CREATE OR REPLACE VIEW criterios_alerta AS
SELECT 24 AS horas_24, 72 AS horas_72, 24 AS minimo_24,
       50::numeric AS limiar_atencao, 100::numeric AS limiar_alerta;

CREATE OR REPLACE FUNCTION chuva_acumulada(referencia timestamptz)
RETURNS TABLE (
    codigo text, nome text, municipio text, chuva_acumulada_24h numeric,
    chuva_acumulada_72h numeric, parcial_24h numeric, parcial_72h numeric,
    validas_24h integer, validas_72h integer
)
LANGUAGE sql STABLE AS $$
    SELECT e.codigo, e.nome, m.nome,
           CASE WHEN j.n24 = c.horas_24 THEN j.s24 END,
           CASE WHEN j.n72 = c.horas_72 THEN j.s72 END,
           j.s24, j.s72, j.n24, j.n72
    FROM estacoes e
    JOIN municipios m USING (codigo_ibge)
    CROSS JOIN criterios_alerta c
    CROSS JOIN LATERAL (
        SELECT count(l.chuva_mm) FILTER (WHERE l.data_hora > referencia - interval '24 hours')::int AS n24,
               count(l.chuva_mm)::int AS n72,
               sum(l.chuva_mm) FILTER (WHERE l.data_hora > referencia - interval '24 hours') AS s24,
               sum(l.chuva_mm) AS s72
        FROM leituras l
        WHERE l.codigo_estacao = e.codigo
          AND l.data_hora > referencia - interval '72 hours'
          AND l.data_hora <= referencia
    ) j;
$$;

CREATE OR REPLACE FUNCTION ranking_chuva(referencia timestamptz, horas integer)
RETURNS TABLE (
    posicao bigint, codigo text, nome text, municipio text, chuva_mm numeric,
    parcial_mm numeric, validas integer, esperadas integer
)
LANGUAGE sql STABLE AS $$
    WITH volumes AS (
        SELECT c.codigo, c.nome, c.municipio,
               CASE WHEN horas = 24 THEN c.chuva_acumulada_24h ELSE c.chuva_acumulada_72h END AS total,
               CASE WHEN horas = 24 THEN c.parcial_24h ELSE c.parcial_72h END AS parcial,
               CASE WHEN horas = 24 THEN c.validas_24h ELSE c.validas_72h END AS n
        FROM chuva_acumulada(referencia) c
        WHERE horas IN (24, 72)
    )
    SELECT CASE WHEN total IS NOT NULL THEN rank() OVER (ORDER BY total DESC NULLS LAST) END,
           codigo, nome, municipio, total, parcial, n, horas
    FROM volumes
    ORDER BY total DESC NULLS LAST, parcial DESC NULLS LAST, codigo;
$$;

CREATE OR REPLACE VIEW estacao_mais_proxima AS
SELECT m.codigo_ibge, m.nome AS municipio, m.populacao,
       perto.codigo AS codigo_estacao, perto.nome AS estacao, perto.metros / 1000 AS distancia_estacao_km
FROM municipios m
CROSS JOIN LATERAL (SELECT ST_PointOnSurface(m.geom)::geography AS ponto) p
LEFT JOIN LATERAL (
    SELECT e.codigo, e.nome, ST_Distance(e.geom::geography, p.ponto) AS metros
    FROM estacoes e
    ORDER BY metros, e.codigo
    LIMIT 1
) perto ON true;

CREATE OR REPLACE FUNCTION classificar_municipios(referencia timestamptz)
RETURNS TABLE (
    codigo_ibge integer, municipio text, populacao integer, codigo_estacao text, estacao text,
    distancia_estacao_km double precision, chuva_acumulada_24h numeric, chuva_acumulada_72h numeric,
    validas_24h integer, validas_72h integer, nivel text
)
LANGUAGE sql STABLE AS $$
    WITH chuva AS MATERIALIZED (SELECT * FROM chuva_acumulada(referencia))
    SELECT p.codigo_ibge, p.municipio, p.populacao, p.codigo_estacao, p.estacao,
           p.distancia_estacao_km, c.chuva_acumulada_24h, c.chuva_acumulada_72h,
           coalesce(c.validas_24h, 0), coalesce(c.validas_72h, 0),
           CASE WHEN coalesce(c.validas_24h, 0) < regra.minimo_24 THEN 'dados_insuficientes'
                WHEN c.parcial_24h >= regra.limiar_alerta THEN 'alerta'
                WHEN c.parcial_24h >= regra.limiar_atencao THEN 'atencao'
                ELSE 'normal' END
    FROM estacao_mais_proxima p
    CROSS JOIN criterios_alerta regra
    LEFT JOIN chuva c ON c.codigo = p.codigo_estacao;
$$;

CREATE OR REPLACE FUNCTION gerar_alertas(referencia timestamptz)
RETURNS bigint LANGUAGE sql VOLATILE AS $$
    WITH escritas AS (
        INSERT INTO alertas (codigo_ibge, codigo_estacao, nivel, chuva_acumulada_24h,
                             chuva_acumulada_72h, validas_24h, validas_72h,
                             distancia_estacao_km, data_hora_referencia)
        SELECT codigo_ibge, codigo_estacao, nivel, chuva_acumulada_24h, chuva_acumulada_72h,
               validas_24h, validas_72h, distancia_estacao_km, referencia
        FROM classificar_municipios(referencia)
        ORDER BY codigo_ibge
        ON CONFLICT (codigo_ibge, data_hora_referencia) DO UPDATE SET
            codigo_estacao = excluded.codigo_estacao, nivel = excluded.nivel,
            chuva_acumulada_24h = excluded.chuva_acumulada_24h,
            chuva_acumulada_72h = excluded.chuva_acumulada_72h,
            validas_24h = excluded.validas_24h, validas_72h = excluded.validas_72h,
            distancia_estacao_km = excluded.distancia_estacao_km
        RETURNING id
    )
    SELECT count(*) FROM escritas;
$$;

CREATE OR REPLACE FUNCTION estacoes_no_raio(lat double precision, lon double precision, raio_km double precision)
RETURNS TABLE (
    codigo text, nome text, municipio text, latitude double precision, longitude double precision,
    distancia_m double precision, distancia_km double precision
)
LANGUAGE sql STABLE AS $$
    WITH origem AS (
        SELECT ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 4674)::geography AS ponto
    )
    SELECT e.codigo, e.nome, m.nome, ST_Y(w.geom), ST_X(w.geom), d.metros, d.metros / 1000
    FROM origem o
    JOIN estacoes e ON ST_DWithin(e.geom::geography, o.ponto, raio_km * 1000)
    JOIN municipios m USING (codigo_ibge)
    CROSS JOIN LATERAL (SELECT ST_Distance(e.geom::geography, o.ponto) AS metros) d
    CROSS JOIN LATERAL (SELECT ST_Transform(e.geom, 4326) AS geom) w
    ORDER BY d.metros, e.codigo;
$$;

CREATE OR REPLACE FUNCTION areas_em_alerta(referencia timestamptz)
RETURNS TABLE (
    id bigint, codigo_ibge integer, municipio text, populacao integer, setor text, nome text, tipo text,
    fonte text, simulada boolean, codigo_estacao text, estacao text, nivel text,
    chuva_acumulada_24h numeric, chuva_acumulada_72h numeric, geom geometry
)
LANGUAGE sql STABLE AS $$
    SELECT r.id, m.codigo_ibge, m.nome, m.populacao, r.setor, r.nome, r.tipo, r.fonte, r.simulada,
           a.codigo_estacao, e.nome, a.nivel, a.chuva_acumulada_24h, a.chuva_acumulada_72h, r.geom
    FROM alertas a
    JOIN municipios m USING (codigo_ibge)
    JOIN areas_de_risco r ON r.codigo_ibge = m.codigo_ibge AND ST_Intersects(r.geom, m.geom)
    LEFT JOIN estacoes e ON e.codigo = a.codigo_estacao
    WHERE a.data_hora_referencia = referencia AND a.nivel = 'alerta';
$$;

CREATE OR REPLACE FUNCTION indicadores(referencia timestamptz)
RETURNS TABLE (
    municipios bigint, estacoes bigint, normal bigint, atencao bigint, alerta bigint,
    dados_insuficientes bigint, populacao_em_alerta bigint, populacao_com_areas bigint
)
LANGUAGE sql STABLE AS $$
    WITH municipios_com_areas AS (
        SELECT DISTINCT codigo_ibge, populacao FROM areas_em_alerta(referencia)
    )
    SELECT (SELECT count(*) FROM municipios), (SELECT count(*) FROM estacoes),
           count(*) FILTER (WHERE a.nivel = 'normal'), count(*) FILTER (WHERE a.nivel = 'atencao'),
           count(*) FILTER (WHERE a.nivel = 'alerta'), count(*) FILTER (WHERE a.nivel = 'dados_insuficientes'),
           coalesce(sum(m.populacao) FILTER (WHERE a.nivel = 'alerta'), 0),
           coalesce((SELECT sum(populacao) FROM municipios_com_areas), 0)
    FROM alertas a JOIN municipios m USING (codigo_ibge)
    WHERE a.data_hora_referencia = referencia;
$$;

CREATE OR REPLACE VIEW estacoes_mapa AS
SELECT e.codigo, e.nome, e.codigo_ibge, m.nome AS municipio, e.altitude,
       ST_Y(w.geom) AS latitude, ST_X(w.geom) AS longitude, ST_AsGeoJSON(w.geom)::jsonb AS geometria
FROM estacoes e
JOIN municipios m USING (codigo_ibge)
CROSS JOIN LATERAL (SELECT ST_Transform(e.geom, 4326) AS geom) w;

CREATE OR REPLACE VIEW municipios_mapa AS
SELECT codigo_ibge, nome, populacao,
       ST_AsGeoJSON(ST_Transform(ST_Multi(ST_SimplifyPreserveTopology(geom, 0.00006)), 4326), 7)::jsonb AS geometria
FROM municipios;

CREATE OR REPLACE VIEW disponibilidade AS
SELECT (SELECT min(data_hora) FROM leituras) AS inicio,
       (SELECT max(data_hora) FROM leituras) AS fim,
       (SELECT count(*) FROM municipios) AS municipios,
       (SELECT count(*) FROM estacoes) AS estacoes,
       (SELECT count(*) FROM areas_de_risco) AS areas_de_risco;

-- Uma referência por mês, priorizando a demonstração de alertas, setores e ranking completo.
CREATE OR REPLACE VIEW referencias_demonstracao AS
WITH vinculos AS MATERIALIZED (
    SELECT p.codigo_estacao, count(*) AS municipios,
           count(*) FILTER (WHERE EXISTS (
               SELECT 1 FROM areas_de_risco r WHERE r.codigo_ibge = p.codigo_ibge
           )) AS municipios_com_areas
    FROM estacao_mais_proxima p
    GROUP BY p.codigo_estacao
), janelas AS MATERIALIZED (
    SELECT l.codigo_estacao, l.data_hora,
           count(l.chuva_mm) OVER janela24 AS validas_24h,
           sum(l.chuva_mm) OVER janela24 AS chuva_24h,
           count(l.chuva_mm) OVER janela72 AS validas_72h,
           sum(l.chuva_mm) OVER janela72 AS chuva_72h
    FROM leituras l
    WHERE l.data_hora >= timestamptz '2023-10-01 00:00:00 America/Sao_Paulo' - interval '72 hours'
      AND l.data_hora <  timestamptz '2023-12-01 00:00:00 America/Sao_Paulo'
    WINDOW estacao_hora AS (PARTITION BY l.codigo_estacao ORDER BY l.data_hora),
           janela24 AS (estacao_hora RANGE BETWEEN interval '23 hours' PRECEDING AND CURRENT ROW),
           janela72 AS (estacao_hora RANGE BETWEEN interval '71 hours' PRECEDING AND CURRENT ROW)
), picos AS (
    SELECT DISTINCT ON (j.data_hora) j.codigo_estacao, j.data_hora, j.chuva_72h
    FROM janelas j CROSS JOIN criterios_alerta c
    WHERE j.validas_72h = c.horas_72 AND j.data_hora >= timestamptz '2023-10-01 00:00:00 America/Sao_Paulo'
    ORDER BY j.data_hora, j.chuva_72h DESC, j.codigo_estacao
), total_alertas AS (
    SELECT j.data_hora, sum(v.municipios)::bigint AS municipios_em_alerta,
           sum(v.municipios_com_areas)::bigint AS municipios_com_areas
    FROM janelas j JOIN vinculos v USING (codigo_estacao)
    CROSS JOIN criterios_alerta c
    WHERE j.validas_24h >= c.minimo_24 AND j.chuva_24h >= c.limiar_alerta
    GROUP BY j.data_hora
)
SELECT DISTINCT ON (mes)
       date_trunc('month', p.data_hora AT TIME ZONE 'America/Sao_Paulo')::date AS mes,
       p.data_hora, p.codigo_estacao, e.nome AS estacao, p.chuva_72h,
       coalesce(a.municipios_em_alerta, 0) AS municipios_em_alerta,
       coalesce(a.municipios_com_areas, 0) AS municipios_com_areas
FROM picos p JOIN estacoes e ON e.codigo = p.codigo_estacao
LEFT JOIN total_alertas a ON a.data_hora = p.data_hora
ORDER BY mes, coalesce(a.municipios_com_areas, 0) DESC, coalesce(a.municipios_em_alerta, 0) DESC,
         p.chuva_72h DESC, p.data_hora, p.codigo_estacao;
