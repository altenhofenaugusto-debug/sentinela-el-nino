# Roteiro de apresentação

**Equipe 8 · Missão 4 · Banco de Dados e Novas Tecnologias · Unochapecó**

O painel ajuda a inspecionar episódios de chuva intensa em Santa Catarina. As estações automáticas do INMET medem precipitação horária. Cada município é associado à estação mais próxima de um ponto de referência no seu território. O PostgreSQL calcula acumulados, aplica os limiares acadêmicos e mostra quais setores do SGB cruzam os territórios classificados em alerta.

## Demonstração das perguntas da banca

1. **Quais estações registraram mais chuva em 72 horas?** Defina a data e a hora pedidas e clique em **Atualizar análise**. Em **Ranking de precipitação**, selecione **72 horas** e mostre volume e cobertura. Todas as posições exigem 72 medições válidas. Volumes parciais são identificados e aparecem sem posição. No pgAdmin, execute o bloco 5 de `database/consultas.sql`.
2. **Quais municípios estariam em alerta e qual estação serviu de base?** Na mesma referência, filtre **Alerta** em **Classificação dos municípios**. A tabela apresenta estação, distância e chuva. Abra um município vermelho no mapa para mostrar a cobertura de 24 e 72 horas. No pgAdmin, execute o bloco 8.
3. **Quais estações ficam até 50 km do ponto escolhido?** Deixe o raio em **50**. Clique em **Selecionar ponto** e depois no ponto indicado pela banca. Mostre o círculo e a lista ordenada por distância. Para ensaio, o ponto de latitude −27,1° e longitude −49,8° retorna Ituporanga (A863, 38,39 km) e Rio do Campo (A861, 38,73 km). O bloco 9 aceita qualquer latitude, longitude e raio.
4. **Quais áreas de risco ficam em municípios em alerta e quantas pessoas vivem nesses municípios?** Abra **Áreas de risco em municípios em alerta**. Clique no nome de um setor para localizá-lo e ativar sua camada no mapa. Mostre o total de população municipal acima da tabela. O card superior abrange todos os municípios em alerta. Os blocos 10 e 11 mostram os setores e as duas somas.

### Referências verificadas na série de 2023

A view `referencias_demonstracao` procura um horário de outubro e outro de novembro que exibam setores, municípios em alerta e estações com 72 horas completas. Ela prioriza o número de municípios em alerta com setores, seguido do número total de municípios em alerta e do maior acumulado de 72 horas nesse horário.

| Referência em Brasília | Líder de 72 horas | Municípios em alerta | População municipal em alerta | Municípios em alerta com setores | População municipal com setores |
| --- | --- | ---: | ---: | ---: | ---: |
| 29/10/2023, 02h | Dionísio Cerqueira (A848), 230,00 mm | 76 | 811.894 | 70 | 792.248 |
| 17/11/2023, 03h | Joaçaba (A841), 209,60 mm | 59 | 633.456 | 57 | 626.908 |

Em outubro, Novo Horizonte (A816, 175,40 mm) e Xanxerê (A858, 128,60 mm) completam as três primeiras posições. Em novembro, vêm Campos Novos (A898, 197,20 mm) e Curitibanos (A860, 170,40 mm). Nas duas referências, a consulta espacial exibiu, respectivamente, 497 e 655 partes de setores. As somas referem-se à população municipal do Censo 2022. Os setores correspondem à edição disponível no SGB.

## O que mostrar no banco

| Requisito | Demonstração |
| --- | --- |
| RF01 | `estacoes_mapa` e marcadores. `ST_MakePoint` recebe primeiro a longitude. `ST_Covers` encontra o município que contém o ponto. |
| RF02 | Abra um marcador e selecione **Consultar leituras horárias**. O filtro e a paginação consultam a série da estação por intervalo. |
| RF03 | Mostre os 295 municípios do IBGE, a chave `codigo_ibge` e a origem da população na tabela SIDRA 4714. |
| RF04 | `chuva_acumulada` usa `SUM` e `COUNT(chuva_mm)` em janelas `(referência − duração, referência]`. Um valor ausente fica fora da soma e da cobertura. Uma leitura zero conta para a cobertura. |
| RF05 | `ST_PointOnSurface` retorna um ponto interno de cada município. Com `geography`, `ST_Distance` mede em metros. A menor distância determina a estação de referência. |
| RF06 | `classificar_municipios` usa `CASE WHEN`; `gerar_alertas` grava com `INSERT ... ON CONFLICT DO UPDATE`. Processe duas vezes o mesmo instante para mostrar a chave única. |
| RF07 | `estacoes_no_raio` converte o ponto do mapa de EPSG:4326 para 4674. `ST_DWithin` filtra pela distância máxima em metros. `ST_Distance` ordena os resultados. |
| RF08 | `ST_Intersects` cruza áreas e municípios em alerta. `indicadores` deduplica por código IBGE para somar a população dos municípios com setores. |
| RNF01 | `geometry_columns` lista Point, Polygon e MultiPolygon com EPSG:4674. Distâncias usam `geography` e GeoJSON usa EPSG:4326. |
| RNF02 | `EXPLAIN (ANALYZE, BUFFERS)` mostra o índice B-tree de `(codigo_estacao, data_hora)` na leitura por estação e intervalo. |
| RNF03 | Demonstre `scripts/importar_leituras.py` e `tests/test_importacao.py`. O parser trata metadados, ponto e vírgula, vírgula decimal, UTC, codificação, campos vazios e `-9999`. |

### Plano de execução observado

O bloco 15 rodou no PostgreSQL 19 com PostGIS 3.7 sobre 210.240 leituras. O plano de 72 horas mostrou `Index Scan using leituras_estacao_hora on leituras`, com **72 linhas** retornadas e condições de índice sobre igualdade de estação e limites temporais. Em uma execução de validação, o PostgreSQL registrou **0,063 ms**. A busca por raio do exemplo usou `estacoes_geography_gist`, retornou duas estações e registrou **0,069 ms**. O tempo depende do ambiente e do cache.

### Conceitos para explicar

- **PostGIS e SRID.** PostGIS acrescenta tipos e funções espaciais ao PostgreSQL. O SRID informa o sistema de referência das coordenadas. O banco usa SIRGAS 2000, com SRID 4674, e a camada GeoJSON é gerada em EPSG:4326 com `ST_Transform` e `ST_AsGeoJSON`.
- **Tipos geométricos.** Uma estação é um `Point`; um setor recortado é um `Polygon`; um município é um `MultiPolygon`, que pode representar ilhas e partes descontínuas. `geometry` serve às relações territoriais. `geography` mede distâncias geodésicas em metros no esferoide.
- **Índices.** GiST usa envoltórias para reduzir o número de geometrias candidatas. O índice B-tree composto permite localizar uma estação e percorrer suas horas no intervalo. Ele também garante unicidade.
- **Chuva e cobertura.** Cada hora tem uma medida de precipitação. A janela inclui a hora de referência e exclui a borda inicial. Com 24 medidas válidas, o painel classifica abaixo de 50 mm como normal, de 50 a menos de 100 mm como atenção e a partir de 100 mm como alerta. Com cobertura menor, exibe dados insuficientes. Os parâmetros ficam em `criterios_alerta`.
- **Alcance da análise.** A estação mede precipitação em um ponto. A associação usa um ponto representativo do território municipal. A classificação acadêmica usa apenas chuva e cobertura. Protocolos operacionais podem considerar outras variáveis. A população dos municípios vem do Censo e representa seus residentes em todo o território.

A [modelagem](modelagem.md) descreve as chaves, os índices e o tratamento da interseção. A documentação da API e o painel podem ficar abertos em abas separadas durante a apresentação.
