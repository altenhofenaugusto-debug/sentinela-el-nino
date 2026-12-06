-- Pergunta 1. Ranking de chuva em 72 horas. Edite a data e a hora de Brasília.
SELECT posicao, nome AS estacao, chuva_mm AS chuva_72h_mm
FROM ranking_chuva('2023-10-29 02:00-03', 72)
WHERE posicao IS NOT NULL
ORDER BY posicao, codigo;
