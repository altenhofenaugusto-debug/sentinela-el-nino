-- Execute no pgAdmin no banco sentinela_el_nino, depois de schema.sql e operacoes.sql.
-- Troque o valor em parametros_demo pela referência escolhida pela banca, em Brasília.
-- O valor inicial vem da própria base. A tabela temporária dura a sessão do pgAdmin.
CREATE TEMP TABLE IF NOT EXISTS parametros_demo (referencia timestamptz NOT NULL);
TRUNCATE parametros_demo;
INSERT INTO parametros_demo
SELECT coalesce((SELECT data_hora FROM referencias_demonstracao
                 ORDER BY municipios_com_areas DESC, municipios_em_alerta DESC, chuva_72h DESC LIMIT 1), fim)
FROM disponibilidade WHERE fim IS NOT NULL;
-- Exemplo de formato para usar a hora informada pela banca:
-- UPDATE parametros_demo SET referencia = timestamptz 'AAAA-MM-DD HH:MM:00 America/Sao_Paulo';

-- 1. Estações automáticas com município e coordenadas no padrão do mapa.
SELECT codigo, nome, municipio, altitude, latitude, longitude FROM estacoes_mapa ORDER BY codigo;

-- 2. Municípios e população oficial.
SELECT codigo_ibge, nome, populacao FROM municipios ORDER BY nome;

-- 3. Acumulado em 24 horas. Chuva acumulada fica nula quando a janela está incompleta.
SELECT c.codigo, c.nome, c.chuva_acumulada_24h, c.parcial_24h, c.validas_24h
FROM parametros_demo p CROSS JOIN LATERAL chuva_acumulada(p.referencia) c ORDER BY c.codigo;

-- 4. Acumulado em 72 horas e cobertura.
SELECT c.codigo, c.nome, c.chuva_acumulada_72h, c.parcial_72h, c.validas_72h
FROM parametros_demo p CROSS JOIN LATERAL chuva_acumulada(p.referencia) c ORDER BY c.codigo;

-- 5. Pergunta 1. Ranking de 72 horas. Use 24 para a janela alternativa.
SELECT r.* FROM parametros_demo p CROSS JOIN LATERAL ranking_chuva(p.referencia, 72) r
ORDER BY r.posicao NULLS LAST, r.parcial_mm DESC NULLS LAST, r.codigo;

-- 6. Estação mais próxima por distância geodésica desde um ponto interno.
SELECT * FROM estacao_mais_proxima ORDER BY municipio;

-- 7. Classificação sem gravar. Consulte a view criterios_alerta para explicar os limiares.
SELECT c.* FROM parametros_demo p CROSS JOIN LATERAL classificar_municipios(p.referencia) c
ORDER BY c.chuva_acumulada_24h DESC NULLS LAST, c.municipio;
SELECT * FROM criterios_alerta;

-- 8. Pergunta 2. Gera os alertas e lista os municípios em alerta e a estação usada.
SELECT gerar_alertas(referencia) AS linhas_processadas FROM parametros_demo;
SELECT m.nome AS municipio, a.codigo_estacao, e.nome AS estacao, a.nivel, a.chuva_acumulada_24h
FROM parametros_demo p JOIN alertas a ON a.data_hora_referencia = p.referencia
JOIN municipios m USING (codigo_ibge)
JOIN estacoes e ON e.codigo = a.codigo_estacao
WHERE a.nivel = 'alerta' ORDER BY a.chuva_acumulada_24h DESC, m.nome;

-- 9. Pergunta 3. Latitude, longitude e raio de 50 km. Troque pelo ponto escolhido.
SELECT * FROM estacoes_no_raio(-27.1, -49.8, 50) ORDER BY distancia_m, codigo;

-- 10. Pergunta 4. Setores em municípios em alerta. ST_Intersects fica dentro de areas_em_alerta.
SELECT r.id, r.setor, r.nome, r.tipo, r.municipio, r.populacao, r.estacao, r.chuva_acumulada_24h,
       ST_AsGeoJSON(ST_Transform(r.geom, 4326))::jsonb AS geometria
FROM parametros_demo p CROSS JOIN LATERAL areas_em_alerta(p.referencia) r
ORDER BY r.municipio, r.nome;

-- 11. População de todos os municípios em alerta e dos que contêm setores, contada por município.
SELECT i.populacao_em_alerta, i.populacao_com_areas
FROM parametros_demo p CROSS JOIN LATERAL indicadores(p.referencia) i;

-- 12. GeoJSON para o Leaflet em longitude, latitude. Redução de vértices só na camada de visualização.
SELECT codigo, nome, geometria FROM estacoes_mapa ORDER BY codigo LIMIT 3;

-- 13. SRIDs declarados no catálogo do PostGIS.
SELECT f_table_name AS tabela, f_geometry_column AS coluna, srid, type AS tipo
FROM geometry_columns WHERE f_table_schema = current_schema() ORDER BY tabela;

-- 14. Índice único composto das leituras e índices espaciais.
SELECT tablename, indexname, indexdef FROM pg_indexes
WHERE schemaname = current_schema()
  AND (tablename = 'leituras' OR indexdef ILIKE '%USING gist%')
ORDER BY tablename, indexname;

-- 15. Planos reais. A janela de 72 h utiliza o índice único (estação, data_hora).
EXPLAIN (ANALYZE, BUFFERS)
SELECT data_hora, chuva_mm FROM leituras
WHERE codigo_estacao = 'A806'
  AND data_hora > (SELECT referencia FROM parametros_demo) - interval '72 hours'
  AND data_hora <= (SELECT referencia FROM parametros_demo)
ORDER BY data_hora;

-- O otimizador pode preferir varredura sequencial para poucas estações.
EXPLAIN (ANALYZE, BUFFERS)
SELECT * FROM estacoes_no_raio(-27.1, -49.8, 50);

-- Referências realmente encontradas em outubro e novembro.
SELECT * FROM referencias_demonstracao;
