-- Mostra o banco, as versões e a quantidade de dados.
SELECT current_database() AS banco,
       current_setting('server_version') AS postgresql,
       PostGIS_Lib_Version() AS postgis,
       municipios, estacoes, areas_de_risco,
       (SELECT count(*) FROM leituras) AS leituras
FROM disponibilidade;
