CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS municipios (
    codigo_ibge integer PRIMARY KEY CHECK (codigo_ibge BETWEEN 4200000 AND 4299999),
    nome text NOT NULL CHECK (btrim(nome) <> ''),
    populacao integer NOT NULL CHECK (populacao > 0),
    geom geometry(MultiPolygon, 4674) NOT NULL CHECK (NOT ST_IsEmpty(geom) AND ST_IsValid(geom))
);

CREATE TABLE IF NOT EXISTS estacoes (
    codigo text PRIMARY KEY CHECK (codigo ~ '^[A-Z][0-9]{3}$'),
    nome text NOT NULL CHECK (btrim(nome) <> ''),
    codigo_ibge integer NOT NULL REFERENCES municipios,
    altitude numeric(7, 2),
    geom geometry(Point, 4674) NOT NULL CHECK (NOT ST_IsEmpty(geom))
);

CREATE TABLE IF NOT EXISTS leituras (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo_estacao text NOT NULL REFERENCES estacoes,
    data_hora timestamptz NOT NULL CHECK (data_hora = date_trunc('hour', data_hora, 'UTC')),
    temperatura numeric(5, 2) CHECK (temperatura BETWEEN -80 AND 65),
    umidade numeric(5, 2) CHECK (umidade BETWEEN 0 AND 100),
    chuva_mm numeric(7, 2) CHECK (chuva_mm BETWEEN 0 AND 500),
    velocidade_vento numeric(6, 2) CHECK (velocidade_vento BETWEEN 0 AND 150),
    pressao numeric(7, 2) CHECK (pressao BETWEEN 500 AND 1150),
    CONSTRAINT leituras_estacao_hora UNIQUE (codigo_estacao, data_hora)
);

CREATE TABLE IF NOT EXISTS areas_de_risco (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo_ibge integer NOT NULL REFERENCES municipios,
    setor text NOT NULL CHECK (btrim(setor) <> ''),
    parte text NOT NULL,
    nome text NOT NULL CHECK (btrim(nome) <> ''),
    tipo text NOT NULL CHECK (tipo IN ('inundacao', 'deslizamento')),
    geom geometry(Polygon, 4674) NOT NULL CHECK (NOT ST_IsEmpty(geom) AND ST_IsValid(geom)),
    fonte text NOT NULL CHECK (btrim(fonte) <> ''),
    simulada boolean NOT NULL DEFAULT false,
    UNIQUE (fonte, setor, parte, tipo, codigo_ibge)
);

CREATE TABLE IF NOT EXISTS alertas (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo_ibge integer NOT NULL REFERENCES municipios,
    codigo_estacao text REFERENCES estacoes,
    nivel text NOT NULL CHECK (nivel IN ('normal', 'atencao', 'alerta', 'dados_insuficientes')),
    chuva_acumulada_24h numeric CHECK (chuva_acumulada_24h >= 0),
    chuva_acumulada_72h numeric CHECK (chuva_acumulada_72h >= 0),
    validas_24h integer NOT NULL CHECK (validas_24h BETWEEN 0 AND 24),
    validas_72h integer NOT NULL CHECK (validas_72h BETWEEN validas_24h AND 72),
    distancia_estacao_km double precision CHECK (distancia_estacao_km >= 0),
    data_hora_referencia timestamptz NOT NULL,
    criado_em timestamptz NOT NULL DEFAULT now(),
    CHECK (nivel = 'dados_insuficientes' OR chuva_acumulada_24h IS NOT NULL),
    CHECK ((codigo_estacao IS NULL) = (distancia_estacao_km IS NULL)),
    UNIQUE (codigo_ibge, data_hora_referencia)
);

CREATE INDEX IF NOT EXISTS municipios_geom_gist ON municipios USING gist (geom);
CREATE INDEX IF NOT EXISTS estacoes_geom_gist ON estacoes USING gist (geom);
CREATE INDEX IF NOT EXISTS estacoes_geography_gist ON estacoes USING gist ((geom::geography));
CREATE INDEX IF NOT EXISTS estacoes_codigo_ibge_idx ON estacoes (codigo_ibge);
CREATE INDEX IF NOT EXISTS areas_risco_geom_gist ON areas_de_risco USING gist (geom);
CREATE INDEX IF NOT EXISTS areas_risco_codigo_ibge_idx ON areas_de_risco (codigo_ibge);
CREATE INDEX IF NOT EXISTS alertas_referencia_nivel_idx ON alertas (data_hora_referencia, nivel);
