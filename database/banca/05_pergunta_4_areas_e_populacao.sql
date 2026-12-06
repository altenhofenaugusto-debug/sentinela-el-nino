-- Pergunta 4. Áreas de risco e total de habitantes nos municípios correspondentes.
-- No pgAdmin, abra View Geometry na coluna geometria para mostrar o mapa.
WITH areas AS (
    SELECT a.codigo_ibge, a.nome AS area, a.tipo, c.municipio, a.geom
    FROM classificar_municipios('2023-10-29 02:00-03') c
    JOIN municipios m USING (codigo_ibge)
    JOIN areas_de_risco a ON a.codigo_ibge = m.codigo_ibge AND ST_Intersects(a.geom, m.geom)
    WHERE c.nivel = 'alerta'
), total AS (
    -- Cada município tem uma única linha na tabela municipios.
    SELECT coalesce(sum(populacao), 0) AS habitantes
    FROM municipios
    WHERE codigo_ibge IN (SELECT codigo_ibge FROM areas)
)
SELECT a.municipio, a.area, a.tipo, t.habitantes,
       ST_Transform(a.geom, 4326) AS geometria
FROM total t LEFT JOIN areas a ON true
ORDER BY a.municipio, a.area;
