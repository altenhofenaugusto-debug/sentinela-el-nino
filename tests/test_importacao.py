from datetime import datetime, timezone
from decimal import Decimal

import pytest

from scripts.importar_areas_risco import tipos_sgb
from scripts.importar_leituras import interpretar_csv, numero

CABECALHO = """REGIAO:;S
UF:;SC
ESTAÇÃO:;São Joaquim
CODIGO (WMO):;A815
LATITUDE:;-28,27
LONGITUDE:;-49,93
ALTITUDE:;1412,0
DATA DE FUNDAÇÃO:;01/01/00
Data;Hora UTC;PRECIPITAÇÃO TOTAL, HORÁRIO (mm);PRESSAO ATMOSFERICA AO NIVEL DA ESTACAO, HORARIA (mB);TEMPERATURA DO AR - BULBO SECO, HORARIA (°C);UMIDADE RELATIVA DO AR, HORARIA (%);VENTO, VELOCIDADE HORARIA (m/s)
"""

LINHAS = """2023/01/01;0000 UTC;0;901,3;22,5;85;1,2
2023/01/01;0100 UTC;-9999;-9999;;-9999,0;
2023/01/01;0200 UTC;1,5;900;20;80;3
2023/01/01;0200 UTC;-9999;900;20;80;3
2023/01/01;0300 UTC;-5;700;10;110;2
2023/01/01;0330 UTC;1;900;20;80;3
"""


@pytest.mark.parametrize("encoding", ["cp1252", "utf-8-sig"])
def test_csv_inmet(encoding):
    meta, linhas, rejeitadas, invalidas = interpretar_csv((CABECALHO + LINHAS).encode(encoding))
    assert meta["nome"] == "São Joaquim"
    assert meta["uf"] == "SC"
    assert meta["latitude"] == "-28,27"
    assert linhas[0] == (
        "A815", datetime(2023, 1, 1, tzinfo=timezone.utc),
        Decimal("22.5"), 85, 0, Decimal("1.2"), Decimal("901.3"),
    )
    assert linhas[1][2:] == (None, None, None, None, None)
    assert linhas[2][4] == Decimal("1.5")
    assert linhas[3][3:5] == (None, None)
    assert rejeitadas == invalidas == 2


@pytest.mark.parametrize("campo", ["-9999", "-9999,0", "", "NaN", "inf", "erro", "-1", "501"])
def test_numero_invalido(campo):
    assert numero(campo, 0, 500) is None


def test_tipo_sgb_composto():
    assert tipos_sgb({"tipolo_g1": "Inundação", "tipolo_e2": "Escorregamento planar"}) == {
        "inundacao", "deslizamento"
    }
    assert tipos_sgb({"cobrade_01": "1.2.1.0.0", "cobrade_04": "11321"}) == {"inundacao", "deslizamento"}
    assert tipos_sgb({"tipolo_g1": "Erosão", "tipolo_e2": "Queda de blocos"}) == set()
