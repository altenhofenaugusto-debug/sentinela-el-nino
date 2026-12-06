# Modelagem da Sentinela do El Niño

```mermaid
erDiagram
    MUNICIPIOS ||--o{ ESTACOES : localiza
    ESTACOES ||--o{ LEITURAS : registra
    MUNICIPIOS ||--o{ AREAS_DE_RISCO : contem
    MUNICIPIOS ||--o{ ALERTAS : recebe
    ESTACOES o|--o{ ALERTAS : fundamenta
    MUNICIPIOS {
        int codigo_ibge PK
        text nome
        int populacao
        MultiPolygon geom
    }
    ESTACOES {
        text codigo PK
        text nome
        int codigo_ibge FK
        numeric altitude
        Point geom
    }
    LEITURAS {
        bigint id PK
        text codigo_estacao FK
        timestamptz data_hora
        numeric temperatura
        numeric umidade
        numeric chuva_mm
        numeric velocidade_vento
        numeric pressao
    }
    AREAS_DE_RISCO {
        bigint id PK
        int codigo_ibge FK
        text setor
        text parte
        text nome
        text tipo
        Polygon geom
        text fonte
        boolean simulada
    }
    ALERTAS {
        bigint id PK
        int codigo_ibge FK
        text codigo_estacao FK
        text nivel
        numeric chuva_acumulada_24h
        numeric chuva_acumulada_72h
        int validas_24h
        int validas_72h
        double distancia_estacao_km
        timestamptz data_hora_referencia
        timestamptz criado_em
    }
```

| Tabela | Decisões |
| --- | --- |
| `municipios` | O código oficial do IBGE é a chave primária e liga a população do SIDRA à malha de 2022. A geometria guarda todo o município, inclusive ilhas e partes descontínuas. |
| `estacoes` | A chave é o código WMO do INMET. Cada ponto conserva as coordenadas do arquivo de origem. `ST_Covers` localiza a instalação na malha e também inclui pontos na divisa. Havendo empate exato na divisa, o menor código IBGE resolve a associação de forma determinística. |
| `leituras` | A chave primária é técnica. A chave única `(codigo_estacao, data_hora)` impede duas medições da mesma estação na mesma hora. `TIMESTAMPTZ` representa um instante absoluto. Os campos meteorológicos aceitam `NULL`. |
| `areas_de_risco` | Cada linha guarda um polígono municipal, uma tipologia e os identificadores do setor e do componente. Uma chave única agrupa `fonte, setor, parte, tipo, codigo_ibge`. Tipologias compostas podem gerar dois registros. |
| `alertas` | Cada município tem uma classificação por instante de referência. São guardados estação, distância, acumulados completos e contagens de cobertura. A estação pode ser nula quando o banco ainda está sem estações. A chave única `(codigo_ibge, data_hora_referencia)` permite reprocessar com `ON CONFLICT`. |

## Geometrias e referências espaciais

PostGIS acrescenta tipos, funções e índices espaciais ao PostgreSQL. Um SRID identifica o sistema de coordenadas. As três colunas espaciais declaram SIRGAS 2000, EPSG:4674, e têm restrições de tipo e validade. `Point` contém uma posição. `Polygon` tem um contorno e pode ter anéis internos. `MultiPolygon` reúne vários polígonos numa geometria.

`geometry` armazena as formas e serve para relações territoriais como cobertura e interseção. Com coordenadas geográficas, sua distância planar seria expressa em graus. O sistema converte as geometrias para `geography` em `ST_Distance` e `ST_DWithin` para medir em metros no esferoide. `ST_PointOnSurface` fornece um ponto interno à geometria municipal. Um centroide poderia cair fora de um município côncavo ou fragmentado. A estação de referência é escolhida pela menor distância desse ponto, com desempate pelo código de estação.

`ST_MakePoint(longitude, latitude)` cria um ponto. `ST_SetSRID` declara a referência das coordenadas existentes. `ST_Transform` converte para outro sistema. A API transforma as formas para EPSG:4326 e usa `ST_AsGeoJSON` para o Leaflet. A simplificação do contorno municipal acontece na view do mapa. As operações de associação, distância e interseção usam a geometria de origem armazenada.

`ST_Intersects` inclui feições com pontos em comum. No importador, `ST_Intersection` recorta um setor no limite do município, `ST_CollectionExtract` conserva a parte poligonal e `ST_Dump` produz uma linha por componente. Contatos que produzem somente linhas ou pontos ficam fora da carga. A soma populacional faz `DISTINCT` por código IBGE antes de somar o total de municípios que contêm áreas.

## Índices

GiST organiza as envoltórias espaciais para descartar candidatos antes do cálculo sobre a geometria ou a distância real. Municípios, estações e áreas têm GiST em `geometry`. O GiST da expressão `geom::geography` das estações corresponde ao filtro `ST_DWithin` da pesquisa por raio.

O índice B-tree da restrição única `leituras_estacao_hora` usa o código da estação como primeiro componente e o instante como segundo. O sistema filtra uma estação e percorre apenas o intervalo temporal pertinente. Alertas também têm índice de referência e nível, empregado nas consultas por instante.
