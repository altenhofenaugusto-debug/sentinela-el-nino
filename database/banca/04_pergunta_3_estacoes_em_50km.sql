-- Pergunta 3. Edite os argumentos na ordem latitude, longitude e raio em km.
SELECT nome AS estacao, municipio, round(distancia_km::numeric, 2) AS km
FROM estacoes_no_raio(-27.1, -49.8, 50)
ORDER BY distancia_m, codigo;
