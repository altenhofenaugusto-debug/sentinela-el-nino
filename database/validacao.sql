-- Conferência pós-importação no banco sentinela_el_nino. Totais por tabela.
SELECT
    (SELECT count(*) FROM municipios) AS municipios,
    (SELECT count(*) FROM estacoes) AS estacoes,
    (SELECT count(*) FROM leituras) AS leituras,
    (SELECT count(*) FROM areas_de_risco) AS areas_de_risco,
    (SELECT count(*) FROM alertas) AS alertas;

SELECT min(data_hora) AS primeira_leitura, max(data_hora) AS ultima_leitura FROM leituras;
SELECT count(*) = 295 AS todos_os_municipios FROM municipios;
SELECT codigo_ibge, nome FROM municipios WHERE populacao IS NULL OR populacao <= 0;

-- Um resultado vazio nas próximas consultas indica que a verificação passou.
SELECT 'municipios' AS tabela, codigo_ibge::text AS chave, ST_SRID(geom) AS srid
FROM municipios WHERE ST_SRID(geom) <> 4674 OR NOT ST_IsValid(geom) OR ST_IsEmpty(geom)
UNION ALL
SELECT 'estacoes', codigo, ST_SRID(geom)
FROM estacoes WHERE ST_SRID(geom) <> 4674 OR NOT ST_IsValid(geom) OR ST_IsEmpty(geom)
UNION ALL
SELECT 'areas_de_risco', id::text, ST_SRID(geom)
FROM areas_de_risco WHERE ST_SRID(geom) <> 4674 OR NOT ST_IsValid(geom) OR ST_IsEmpty(geom);

SELECT codigo_estacao, data_hora, count(*) FROM leituras
GROUP BY codigo_estacao, data_hora HAVING count(*) > 1;
SELECT e.codigo, e.nome FROM estacoes e
WHERE NOT EXISTS (SELECT 1 FROM leituras l WHERE l.codigo_estacao = e.codigo);
SELECT e.codigo, m.nome FROM estacoes e JOIN municipios m USING (codigo_ibge)
WHERE NOT ST_Covers(m.geom, e.geom);
SELECT a.id, a.setor FROM areas_de_risco a JOIN municipios m USING (codigo_ibge)
WHERE NOT ST_Intersects(a.geom, m.geom);

SELECT count(*) FILTER (WHERE chuva_mm IS NULL) AS chuva_ausente,
       count(*) FILTER (WHERE chuva_mm = 0) AS horas_sem_chuva,
       count(*) FILTER (WHERE temperatura IS NULL) AS temperatura_ausente,
       count(*) FILTER (WHERE umidade IS NULL) AS umidade_ausente,
       count(*) FILTER (WHERE velocidade_vento IS NULL) AS vento_ausente,
       count(*) FILTER (WHERE pressao IS NULL) AS pressao_ausente
FROM leituras;

SELECT e.codigo, e.nome, count(l.id) AS horas_registradas, count(l.chuva_mm) AS chuvas_validas
FROM estacoes e LEFT JOIN leituras l ON l.codigo_estacao = e.codigo
GROUP BY e.codigo, e.nome ORDER BY e.codigo;

SELECT fonte, simulada, tipo, count(*) AS poligonos, count(DISTINCT setor) AS setores
FROM areas_de_risco GROUP BY fonte, simulada, tipo ORDER BY fonte, tipo;
SELECT * FROM referencias_demonstracao;
