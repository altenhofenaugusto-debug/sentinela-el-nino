-- Execute um comando por vez, na mesma aba. A leitura é fictícia.
BEGIN;

INSERT INTO leituras (codigo_estacao, data_hora, chuva_mm)
VALUES ('A848', '2030-01-15 12:00-03', 12.50)
RETURNING id, codigo_estacao, chuva_mm;

UPDATE leituras SET chuva_mm = 18.75
WHERE codigo_estacao = 'A848' AND data_hora = '2030-01-15 12:00-03'
RETURNING id, codigo_estacao, chuva_mm;

DELETE FROM leituras
WHERE codigo_estacao = 'A848' AND data_hora = '2030-01-15 12:00-03'
RETURNING id, codigo_estacao, chuva_mm;

-- Confirma a exclusão. O resultado é zero.
SELECT count(*) AS leituras_restantes
FROM leituras
WHERE codigo_estacao = 'A848' AND data_hora = '2030-01-15 12:00-03';

ROLLBACK;
