-- Pergunta 2. Municípios em alerta e estações de referência.
SELECT municipio, estacao, codigo_estacao, chuva_acumulada_24h AS chuva_24h_mm
FROM classificar_municipios('2023-10-29 02:00-03')
WHERE nivel = 'alerta'
ORDER BY chuva_24h_mm DESC, municipio;
