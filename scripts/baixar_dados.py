"""Baixa os arquivos oficiais de Santa Catarina no diretório data."""

import argparse
import io
import json
import shutil
import ssl
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile

DADOS = Path(__file__).resolve().parents[1] / "data"
INMET = "https://portal.inmet.gov.br/uploads/dadoshistoricos/2023.zip"
MALHA = ("https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/"
         "malhas_municipais/municipio_2022/UFs/SC/SC_Municipios_2022.zip")
SIDRA = "https://apisidra.ibge.gov.br/values/t/4714/n6/in%20n3%2042/v/93/p/2022"
SGB = "https://geoportal.sgb.gov.br/server/rest/services/gestaoterritorial/risco/FeatureServer/0"
ARQUIVOS = {
    "inmet": ("inmet/2023.zip", INMET),
    "malha": ("ibge/SC_Municipios_2022.zip", MALHA),
    "populacao": ("ibge/populacao_2022.json", SIDRA),
    "risco": ("areas_risco/sgb_sc.geojson", SGB),
}


def abrir(url):
    return urlopen(Request(url, headers={"User-Agent": "SentinelaElNino/1.0 (projeto academico)"}), timeout=90)


def baixar_arquivo(url, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(destino.suffix + ".part")
    try:
        with abrir(url) as origem, parcial.open("wb") as saida:
            shutil.copyfileobj(origem, saida)
        if destino.suffix == ".zip":
            with ZipFile(parcial) as arquivo:
                if not arquivo.namelist():
                    raise ValueError("ZIP vazio")
        if destino.suffix == ".json":
            json.loads(parcial.read_bytes())
        parcial.replace(destino)
    finally:
        parcial.unlink(missing_ok=True)


def consulta_sgb(**parametros):
    url = f"{SGB}/query?{urlencode(parametros)}"
    try:
        with abrir(url) as origem:
            dados = json.load(origem)
    except URLError as erro:
        # O curl do Windows usa o repositório de certificados do sistema (Schannel).
        if sys.platform != "win32" or not isinstance(erro.reason, ssl.SSLCertVerificationError):
            raise
        resultado = subprocess.run(["curl.exe", "-fsSL", "--max-time", "90", url],
                                   capture_output=True, check=False)
        if resultado.returncode:
            raise OSError(resultado.stderr.decode(errors="replace").strip()) from erro
        dados = json.loads(resultado.stdout)
    if "error" in dados:
        raise ValueError(f"Geoportal SGB: {dados['error']}")
    return dados


def baixar_sgb(destino):
    filtro = "uf = 'SC'"
    indice = consulta_sgb(where=filtro, returnIdsOnly="true", f="json")
    ids = sorted(indice["objectIds"])
    if not ids:
        raise ValueError("O SGB não retornou setores para Santa Catarina")
    campo_id = indice["objectIdFieldName"]
    campos = [campo_id, "uf", "municipio", "num_setor", "local"]
    for i in range(1, 6):
        campos.extend([f"tipolo_g{i}", f"tipolo_e{i}", f"cobrade_0{i}"])
    feicoes = []
    for inicio in range(0, len(ids), 400):
        lote = ids[inicio:inicio + 400]
        dados = consulta_sgb(
            where=filtro, objectIds=",".join(map(str, lote)), outFields=",".join(campos),
            outSR=4326, returnGeometry="true", f="geojson",
        )
        if len(dados["features"]) != len(lote) or dados.get("exceededTransferLimit"):
            raise ValueError("O SGB retornou um lote incompleto")
        feicoes.extend(dados["features"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".part")
    try:
        parcial.write_text(json.dumps({"type": "FeatureCollection", "features": feicoes}), encoding="utf-8")
        parcial.replace(destino)
    finally:
        parcial.unlink(missing_ok=True)


def csv_catarinenses(caminho):
    """Entrega um CSV por vez, sem extrair arquivos de outras UFs."""
    with ZipFile(caminho) as arquivo:
        for item in sorted(arquivo.namelist()):
            nome = Path(item).name
            if nome.upper().startswith("INMET_S_SC_") and nome.lower().endswith(".csv"):
                yield nome, io.BytesIO(arquivo.read(item))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fontes", nargs="*", metavar="FONTE", help="inmet, malha, populacao ou risco")
    parser.add_argument("--atualizar", action="store_true", help="Substitui cópias locais da fonte")
    args = parser.parse_args()
    erros = 0
    for chave in args.fontes or ARQUIVOS:
        if chave not in ARQUIVOS:
            parser.error(f"Fonte desconhecida: {chave}")
        nome, url = ARQUIVOS[chave]
        destino = DADOS / nome
        try:
            if destino.exists() and not args.atualizar:
                print(f"Já disponível: {nome}", flush=True)
                continue
            print(f"Baixando {chave} de {url}", flush=True)
            if chave == "risco":
                baixar_sgb(destino)
            else:
                baixar_arquivo(url, destino)
            print(f"Salvo: {nome} ({destino.stat().st_size:,} bytes)", flush=True)
        except (OSError, ValueError, KeyError) as erro:
            print(f"Falha em {chave}: {erro}. Arquivo esperado: {destino}", file=sys.stderr, flush=True)
            erros += 1
    return bool(erros)


if __name__ == "__main__":
    sys.exit(main())
