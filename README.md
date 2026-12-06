# Sentinela do El Niño

Painel local de análise da chuva histórica em Santa Catarina para a Missão 4 da disciplina Banco de Dados e Novas Tecnologias da Unochapecó. A aplicação combina medições horárias do INMET, municípios e população do IBGE, e setores de risco do Serviço Geológico do Brasil. O PostgreSQL calcula os acumulados, a estação de referência, os alertas e as interseções exibidas no mapa.

## Instalação no Windows

Use Python 3.13 e PostgreSQL com PostGIS. O ambiente de validação usou Python 3.13.16, PostgreSQL 19.0 e PostGIS 3.7.0. A aplicação usa FastAPI, Uvicorn, Psycopg, Pandas, GeoPandas e Leaflet. As versões Python diretas estão em [requirements.txt](requirements.txt).

1. No **Stack Builder**, selecione **PostgreSQL 19 (x64)**, abra **Spatial Extensions** e instale **PostGIS 3.7** para essa instância. Se a opção estiver indisponível, baixe o instalador oficial para PostgreSQL 19 x64 e selecione o diretório da instância existente. Quando o assistente oferecer criação de banco espacial, deixe essa opção desmarcada. O script configura o banco do projeto. [Instalação do PostGIS no Windows](https://www.postgis.net/documentation/getting_started/install_windows/released_versions/)
2. Na pasta do projeto, configure o ambiente. Se ainda não existir um arquivo `.env`, copie `.env.example`. Preencha `DB_PASSWORD` diretamente no arquivo e ajuste porta, host e usuário se necessário. Use o nome de banco `sentinela_el_nino`. Um valor de senha com espaços ou caracteres especiais pode ser colocado entre aspas simples em `.env`.
3. Execute os comandos abaixo a partir da raiz do projeto.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.baixar_dados
.\.venv\Scripts\python.exe -m scripts.importar_tudo
```

O usuário do PostgreSQL precisa de permissão para criar o banco e ativar PostGIS. O comando `--preparar` executa somente essa etapa, com as tabelas e rotinas. A importação usa uma transação para a carga e impede importações simultâneas. Repita a importação para reaplicar os dados, sem duplicar chaves. O processamento não recria outros bancos.

## Fontes e download manual

| Arquivo local | Fonte | Conteúdo |
| --- | --- | --- |
| `data/inmet/2023.zip` | [ZIP anual do INMET](https://portal.inmet.gov.br/uploads/dadoshistoricos/2023.zip) | Estações automáticas e leituras de 2023. O script abre somente os CSVs de SC no pacote nacional. |
| `data/ibge/SC_Municipios_2022.zip` | [Malha oficial do IBGE](https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_municipais/municipio_2022/UFs/SC/) | Limites dos 295 municípios. Mantenha o arquivo ZIP. |
| `data/ibge/populacao_2022.json` | [API SIDRA para SC](https://apisidra.ibge.gov.br/values/t/4714/n6/in%20n3%2042/v/93/p/2022) | Tabela 4714, variável 93, período 2022, nível municipal em SC. A chave da junção é `D1C`, código IBGE. |
| `data/areas_risco/sgb_sc.geojson` | [Camada oficial do SGB](https://geoportal.sgb.gov.br/server/rest/services/gestaoterritorial/risco/FeatureServer/0) | Setores de SC em GeoJSON, com geometria em EPSG:4326. |

Para refazer uma fonte, execute `python -m scripts.baixar_dados risco --atualizar`, substituindo `risco` por `inmet`, `malha` ou `populacao` quando necessário. Use o Python da `.venv`. Se o download automático do SGB falhar, abra a [consulta GeoJSON oficial filtrada para SC](https://geoportal.sgb.gov.br/server/rest/services/gestaoterritorial/risco/FeatureServer/0/query?where=uf%3D%27SC%27&outFields=*&returnGeometry=true&outSR=4326&f=geojson) e salve o conteúdo em `data/areas_risco/sgb_sc.geojson`. O script padrão baixa essa camada em lotes e confere se recebeu todos os setores listados. Com os quatro arquivos no lugar, execute `python -m scripts.importar_tudo` sem conexão externa.

A carga oficial associa os pontos das estações aos limites do IBGE. O nome da estação vem do INMET e pode ser diferente do município de instalação. Para os setores do SGB, as tipologias de inundação, enchente e enxurrada entram na camada de inundação. Deslizamentos e escorregamentos entram na camada de deslizamento. Um setor com as duas tipologias aparece nas duas camadas, e setores que atravessam divisas são recortados por município. O banco guarda a identificação de origem para rastreabilidade. Quando a equipe disponibilizar áreas demonstrativas, `python -m scripts.importar_tudo --simuladas` lê `data/areas_risco/simuladas.geojson` com propriedades `id`, `nome` e `tipo` (`inundacao` ou `deslizamento`). O painel marca essas feições como simuladas.

## Executar e testar

Clique duas vezes em `iniciar.bat` ou abra o PowerShell na pasta do projeto. A inicialização consulta o banco e reutiliza a carga existente.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

- [Painel e mapa](http://localhost:8000)
- [Documentação automática do FastAPI](http://localhost:8000/docs)
- [Estado da conexão e do PostGIS](http://localhost:8000/api/health)

Depois de `--preparar` ou da importação, execute os testes abaixo. A parte de integração cria um esquema temporário no banco exclusivo e desfaz a transação ao terminar. O relatório do Pytest informa quando uma integração depende de conexão ou extensão ainda indisponível.

```powershell
.\.venv\Scripts\python.exe -m scripts.importar_tudo --verificar
.\.venv\Scripts\python.exe -m pytest -q -rs
```

Para usar o pgAdmin, conecte-se ao banco `sentinela_el_nino` e abra [consultas.sql](database/consultas.sql) e [validacao.sql](database/validacao.sql) no Query Tool. As consultas de apresentação reutilizam as rotinas de [operacoes.sql](database/operacoes.sql) chamadas pela API. Consulte a [modelagem](docs/modelagem.md) e o [roteiro da banca](docs/apresentacao.md).

## Interpretação e limites

- O cabeçalho `Hora UTC` do arquivo anual do INMET estabelece o fuso de origem. A coluna `Precipitação total, horário (mm)` fornece o volume da hora associado ao horário do registro. As janelas incluem registros no instante final e excluem os da borda inicial. O painel exibe o horário de Brasília. O ano completo no arquivo está em UTC, portanto os extremos em Brasília são 31/12/2022 às 21h e 31/12/2023 às 20h. [Dados históricos do INMET](https://portal.inmet.gov.br/dadoshistoricos)
- Chuva zero é uma medição válida. Medição ausente fica como `NULL`. O ranking indica os volumes parciais e atribui posição apenas a séries completas.
- Os limiares acadêmicos de 50 e 100 mm em 24 horas partem da chuva registrada na estação mais próxima de um ponto interno ao município. O painel aplica cobertura mínima de 24 medições válidas. Os alertas oficiais são emitidos pela Defesa Civil.
- A população exibida é a população residente do município no Censo 2022. Os setores do SGB refletem a edição disponível no Geoportal no momento do download e podem ter sido mapeados depois de 2023. A sobreposição situa os setores em relação aos alertas históricos da aplicação.
- O Leaflet é distribuído localmente com sua licença BSD-2-Clause. Sem internet, os limites municipais, as estações, os setores e a análise continuam disponíveis a partir do banco local. Os mosaicos do OpenStreetMap e os assets externos da página Swagger exigem internet. [Leaflet](https://leafletjs.com/download.html), [OpenStreetMap](https://www.openstreetmap.org/copyright)
