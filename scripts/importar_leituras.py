import csv
import re
import unicodedata
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from io import StringIO

import pandas as pd

VARIAVEIS = {
    "temperatura": ("TEMPERATURA DO AR - BULBO SECO", -80, 65),
    "umidade": ("UMIDADE RELATIVA DO AR", 0, 100),
    "chuva": ("PRECIPITACAO TOTAL", 0, 500),
    "vento": ("VENTO, VELOCIDADE", 0, 150),
    "pressao": ("PRESSAO ATMOSFERICA AO NIVEL DA ESTACAO", 500, 1150),
}


def normalizar(texto):
    decomposicao = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in decomposicao if not unicodedata.combining(c)).strip().upper()


def numero(valor, minimo, maximo):
    try:
        n = Decimal(str(valor).strip().replace(",", "."))
        if n.is_finite() and minimo <= n <= maximo:
            return n
    except InvalidOperation:
        pass
    return None


def decodificar(conteudo):
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return conteudo.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("Codificação do CSV não reconhecida")


def interpretar_csv(conteudo):
    texto = decodificar(conteudo)
    linhas = texto.splitlines()
    meta = {}
    for indice, linha in enumerate(csv.reader(linhas, delimiter=";")):
        if len(linha) > 1:
            chave = normalizar(linha[0]).rstrip(":")
            if chave in {"DATA", "DATA (YYYY-MM-DD)"}:
                cabecalho = indice
                break
            meta[chave] = linha[1].strip()
    else:
        raise ValueError("Cabeçalho Data;Hora UTC não encontrado")
    if meta.get("UF") != "SC" or not re.fullmatch(r"[A-Z][0-9]{3}", meta.get("CODIGO (WMO)", "")):
        raise ValueError("UF ou código WMO inválido")
    estacao = {
        "codigo": meta["CODIGO (WMO)"],
        "nome": meta["ESTACAO"],
        "uf": meta["UF"],
        "latitude": meta["LATITUDE"],
        "longitude": meta["LONGITUDE"],
        "altitude": meta.get("ALTITUDE"),
    }
    tabela = pd.read_csv(StringIO(texto), sep=";", skiprows=cabecalho, dtype=str, keep_default_na=False)
    colunas = [normalizar(coluna) for coluna in tabela.columns]
    if not colunas[1].startswith("HORA UTC"):
        raise ValueError("Fuso UTC não identificado no cabeçalho")
    usadas = []
    for prefixo, minimo, maximo in VARIAVEIS.values():
        candidatas = [i for i, coluna in enumerate(colunas) if coluna.startswith(prefixo)]
        if len(candidatas) != 1:
            raise ValueError(f"Coluna ausente ou ambígua: {prefixo}")
        usadas.append((candidatas[0], minimo, maximo))
    registros = {}
    rejeitados = invalidos = 0
    for valores in tabela.itertuples(index=False, name=None):
        hora = re.fullmatch(r"([01]\d|2[0-3])(?::?00)(?:\s*UTC)?", valores[1].strip().upper())
        try:
            if hora is None:
                raise ValueError("Hora fora da grade horária")
            data = datetime.fromisoformat(valores[0].strip().replace("/", "-"))
            data = data.replace(hour=int(hora[1]), tzinfo=timezone.utc)
        except ValueError:
            rejeitados += 1
            continue
        medidas = tuple(numero(valores[i], minimo, maximo) for i, minimo, maximo in usadas)
        invalidos += sum(
            medida is None and str(valores[i]).strip().replace(",", ".") not in {"", "-9999", "-9999.0", "-9999.00"}
            for medida, (i, _, _) in zip(medidas, usadas)
        )
        if data in registros:
            rejeitados += 1
            if sum(m is not None for m in medidas) <= sum(m is not None for m in registros[data]):
                continue
        registros[data] = medidas
    return estacao, [(estacao["codigo"], data, *medidas) for data, medidas in registros.items()], rejeitados, invalidos


def importar_leituras(conn, registros):
    with conn.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO leituras (codigo_estacao, data_hora, temperatura, umidade, chuva_mm,
                                  velocidade_vento, pressao)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (codigo_estacao, data_hora) DO UPDATE SET
                temperatura = excluded.temperatura, umidade = excluded.umidade,
                chuva_mm = excluded.chuva_mm, velocidade_vento = excluded.velocidade_vento,
                pressao = excluded.pressao
            WHERE (leituras.temperatura, leituras.umidade, leituras.chuva_mm, leituras.velocidade_vento,
                   leituras.pressao) IS DISTINCT FROM
                  (excluded.temperatura, excluded.umidade, excluded.chuva_mm, excluded.velocidade_vento,
                   excluded.pressao)
        """, registros)
