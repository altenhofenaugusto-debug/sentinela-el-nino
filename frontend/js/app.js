"use strict";

const $ = id => document.getElementById(id);
const niveis = {
  normal: { nome: "Normal", cor: "#258360" },
  atencao: { nome: "Atenção", cor: "#e6ab35" },
  alerta: { nome: "Alerta", cor: "#d74859" },
  dados_insuficientes: { nome: "Dados insuficientes", cor: "#76879d" }
};
const tipos = { inundacao: "Inundação", deslizamento: "Deslizamento" };
const numeros = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });
const datas = new Intl.DateTimeFormat("pt-BR", {
  timeZone: "America/Sao_Paulo", dateStyle: "short", timeStyle: "short"
});
const partesData = new Intl.DateTimeFormat("pt-BR", {
  timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23"
});

const estado = {
  disponibilidade: null, referencia: null, alertas: [], porMunicipio: new Map(),
  chuva: new Map(), riscosAlerta: new Set(), camadas: {}, feicoesRisco: new Map(),
  ranking: null, rankingCompleto: null, ponto: null, relatorio: null, buscaRaio: null, consultaLeituras: null
};
const totalCampos = [
  "municipios", "estacoes", "normal", "atencao", "alerta", "dados_insuficientes", "populacao_em_alerta"
];
const mapa = L.map("mapa", { zoomSnap: 0.5, scrollWheelZoom: false }).setView([-27.2, -50.3], 7);
mapa.attributionControl.setPrefix('<a href="https://leafletjs.com/">Leaflet</a>');
const base = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
});
base.on("tileerror", () => { $("mapa-base").hidden = false; });
base.on("tileload", () => { $("mapa-base").hidden = true; });
base.addTo(mapa);
const grupos = { raio: L.layerGroup().addTo(mapa) };

function elemento(tag, texto, classe) {
  const el = document.createElement(tag);
  if (texto !== undefined) el.textContent = texto;
  if (classe) el.className = classe;
  return el;
}

function botao(texto, acao) {
  const el = elemento("button", texto, "texto-botao");
  el.type = "button";
  el.addEventListener("click", acao);
  return el;
}

function valor(v, unidade = "") {
  return v === null || v === undefined ? "—" : numeros.format(Number(v)) + unidade;
}

function dataLocal(iso) {
  const p = Object.fromEntries(partesData.formatToParts(new Date(iso)).map(item => [item.type, item.value]));
  return p.year + "-" + p.month + "-" + p.day + "T" + p.hour + ":" + p.minute;
}

function isoBrasilia(dataHora) {
  // A série é de 2023. Santa Catarina esteve em UTC−03:00 durante todo o período.
  return dataHora + ":00-03:00";
}

async function api(caminho, parametros = {}, opcoes = {}) {
  const busca = new URLSearchParams(parametros);
  const resposta = await fetch("/api" + caminho + (busca.size ? "?" + busca : ""), opcoes);
  if (!resposta.ok) {
    const erro = await resposta.json().catch(() => ({}));
    throw new Error(typeof erro.detail === "string" ? erro.detail : "Falha na consulta (" + resposta.status + ").");
  }
  return resposta.json();
}

function mensagem(alvo, texto, erro = false) {
  alvo.textContent = texto;
  alvo.classList.toggle("erro", erro);
}

function tabela(id, linhas, vazio, colunas, anexar = false) {
  const corpo = $(id);
  if (!anexar) corpo.replaceChildren();
  if (!linhas.length && corpo.children.length === 0) {
    const tr = elemento("tr");
    const td = elemento("td", vazio);
    td.colSpan = colunas;
    tr.append(td);
    corpo.append(tr);
    return;
  }
  const fragmento = document.createDocumentFragment();
  for (const campos of linhas) {
    const linha = elemento("tr");
    for (const campo of campos) {
      const td = elemento("td");
      td.append(campo instanceof Node ? campo : String(campo ?? "—"));
      linha.append(td);
    }
    fragmento.append(linha);
  }
  corpo.append(fragmento);
}

function listaDetalhes(campos) {
  const lista = elemento("dl");
  for (const [rotulo, dado] of Object.entries(campos)) {
    lista.append(elemento("dt", rotulo), elemento("dd", dado ?? "—"));
  }
  return lista;
}

function detalhes(titulo, campos) {
  const bloco = elemento("div", undefined, "detalhes-mapa");
  bloco.append(elemento("h3", titulo), listaDetalhes(campos));
  return bloco;
}

function detalheMunicipio(p) {
  const a = estado.porMunicipio.get(p.codigo_ibge);
  return detalhes(p.nome, {
    "População (2022)": valor(p.populacao),
    "Classificação": a ? niveis[a.nivel].nome : "Aguardando análise",
    "Estação": a?.estacao ? a.estacao + " · " + a.codigo_estacao : "—",
    "Distância": valor(a?.distancia_estacao_km, " km"),
    "Chuva em 24 h": valor(a?.chuva_acumulada_24h, " mm"),
    "Chuva em 72 h": valor(a?.chuva_acumulada_72h, " mm"),
    "Cobertura": a ? a.validas_24h + "/24 h · " + a.validas_72h + "/72 h" : "—"
  });
}

function detalheEstacao(p, popup) {
  const c = estado.chuva.get(p.codigo);
  const bloco = detalhes(p.nome, {
    "Código INMET": p.codigo, "Município": p.municipio, "Altitude": valor(p.altitude, " m"),
    "Coordenadas": p.latitude.toFixed(5) + ", " + p.longitude.toFixed(5),
    "Chuva 24 h / 72 h": valor(c?.chuva_acumulada_24h, " mm") + " / " + valor(c?.chuva_acumulada_72h, " mm"),
    "Cobertura": c ? c.validas_24h + "/24 h · " + c.validas_72h + "/72 h" : "—"
  });
  const leitura = elemento("div", undefined, "leitura-estacao");
  const ultima = elemento("p", estado.referencia ? "Consultando a leitura mais recente…" : "Aguardando análise.");
  leitura.append(ultima);
  bloco.append(leitura);
  const cartao = elemento("div", undefined, "cartao-estacao");
  cartao.append(bloco, botao("Consultar leituras horárias", () => abrirLeituras(p)));
  if (estado.referencia) {
    const inicio = new Date(new Date(estado.referencia).getTime() - 24 * 3600000).toISOString();
    api("/estacoes/" + p.codigo + "/leituras", { inicio, fim: estado.referencia, limite: 1 })
      .then(({ leituras }) => {
        const l = leituras[0];
        if (!l) {
          ultima.textContent = "Sem registros nas últimas 24 horas.";
          return;
        }
        ultima.textContent = "Leitura de " + datas.format(new Date(l.data_hora));
        leitura.append(listaDetalhes({
          "Temperatura": valor(l.temperatura, " °C"),
          "Umidade": valor(l.umidade, "%"),
          "Vento": valor(l.velocidade_vento, " m/s"),
          "Pressão": valor(l.pressao, " hPa")
        }));
      })
      .catch(erro => mensagem(ultima, erro.message, true))
      .finally(() => {
        if (popup.isOpen() && popup.getContent() === cartao) {
          popup.update();
          enquadrarPopupEstacao(popup);
        }
      });
  }
  return cartao;
}

function enquadrarPopupEstacao(popup) {
  requestAnimationFrame(() => {
    if (!popup.isOpen()) return;
    const margem = 10;
    const altura = window.visualViewport?.height ?? window.innerHeight;
    const { top, bottom } = popup.getElement().getBoundingClientRect();
    if (top < margem) window.scrollBy(0, top - margem);
    else if (bottom > altura - margem) window.scrollBy(0, bottom - altura + margem);
  });
}

function detalheRisco(p) {
  const a = estado.porMunicipio.get(p.codigo_ibge);
  return detalhes(p.nome, {
    "Setor": p.setor, "Tipo": tipos[p.tipo], "Município": p.municipio,
    "População municipal": valor(p.populacao), "Origem": p.simulada ? p.fonte + " (simulada)" : p.fonte,
    "Classificação municipal": a ? niveis[a.nivel].nome : "Aguardando análise",
    "Chuva em 24 h": valor(a?.chuva_acumulada_24h, " mm")
  });
}

function corMunicipio(feicao) {
  const nivel = estado.porMunicipio.get(feicao.properties.codigo_ibge)?.nivel ?? "dados_insuficientes";
  const preenchimento = niveis[nivel].cor;
  return { color: preenchimento, weight: 1.15, opacity: .91, fillColor: preenchimento, fillOpacity: .43 };
}

function corRisco(feicao) {
  const p = feicao.properties;
  const cor = p.tipo === "inundacao" ? "#2156ba" : "#8133a7";
  const alerta = estado.riscosAlerta.has(p.id);
  return { color: cor, weight: alerta ? 2.5 : 1.35, fillOpacity: alerta ? .58 : .23, dashArray: p.simulada ? "4 4" : null };
}

function trocarCamada(nome, ativa) {
  $("camada-" + nome).checked = ativa;
  const camada = estado.camadas[nome];
  if (camada) {
    if (ativa) camada.addTo(mapa);
    else camada.remove();
  }
}

function montarCamadas(municipios, estacoes, riscos) {
  const opcoes = { renderer: L.canvas({ padding: .4 }) };
  estado.camadas.municipios = L.geoJSON(municipios, {
    ...opcoes, style: corMunicipio,
    onEachFeature: (feicao, camada) => camada.bindPopup(() => detalheMunicipio(feicao.properties))
  });
  const paneEsta = mapa.getPane("estacoes") ?? mapa.createPane("estacoes");
  paneEsta.style.zIndex = 475;
  const desenhoEstacoes = L.canvas({ pane: "estacoes", padding: .4 });
  estado.camadas.estacoes = L.geoJSON(estacoes, {
    pointToLayer: (_feicao, pos) => L.circleMarker(pos, {
      pane: "estacoes", renderer: desenhoEstacoes, radius: 5.8,
      weight: 1.6, color: "#fff", fillColor: "#153c69", fillOpacity: 1
    }),
    onEachFeature: (feicao, camada) => {
      const popup = L.popup({
        className: "popup-estacao", minWidth: 228, maxWidth: 228, autoPanPadding: [12, 12]
      });
      const enquadrar = () => enquadrarPopupEstacao(popup);
      camada.bindPopup(popup);
      camada.on("popupopen", () => {
        popup.setContent(detalheEstacao(feicao.properties, popup));
        mapa.on("moveend", enquadrar);
        enquadrar();
      });
      camada.on("popupclose", () => mapa.off("moveend", enquadrar));
    }
  });
  for (const tipo of Object.keys(tipos)) {
    estado.camadas[tipo] = L.geoJSON(riscos, {
      ...opcoes, filter: feicao => feicao.properties.tipo === tipo, style: corRisco,
      onEachFeature: (feicao, camada) => {
        estado.feicoesRisco.set(feicao.properties.id, camada);
        camada.bindPopup(() => detalheRisco(feicao.properties));
      }
    });
  }
  for (const nome of Object.keys(estado.camadas)) trocarCamada(nome, $("camada-" + nome).checked);
  ajustarMapa();
}

function ajustarMapa() {
  const limites = estado.camadas.municipios?.getBounds();
  if (limites?.isValid()) mapa.fitBounds(limites, { padding: [18, 18], maxZoom: 9 });
  else mapa.setView([-27.2, -50.3], 7);
}

function textoBusca(texto) {
  return texto.normalize("NFD").replace(/\p{M}/gu, "")
    .toLocaleLowerCase("pt-BR").trim().replace(/\s+/g, " ");
}

function renderMunicipios() {
  const filtro = $("filtro-nivel").value;
  const busca = textoBusca($("busca-municipios").value);
  const municipios = estado.alertas.filter(a =>
    (!filtro || a.nivel === filtro) && textoBusca(a.municipio).includes(busca)
  );
  const linhas = municipios.map(a => [
    a.municipio, valor(a.populacao), elemento("span", niveis[a.nivel].nome, "etiqueta " + a.nivel),
    a.estacao ? a.estacao + " · " + a.codigo_estacao : "—", valor(a.distancia_estacao_km, " km"),
    valor(a.chuva_acumulada_24h, " mm"), valor(a.chuva_acumulada_72h, " mm")
  ]);
  const vazio = busca ? "Nenhum município corresponde à busca nesta classificação." : "Nenhum município nesta classificação.";
  tabela("linhas-municipios", linhas, vazio, 7);
}

function renderRiscos(riscos, resumo) {
  estado.riscosAlerta = new Set(riscos.features.map(feicao => feicao.properties.id));
  const linhas = riscos.features.map(({ properties: p }) => [
    botao(p.nome, () => localizarRisco(p)), tipos[p.tipo], p.municipio,
    valor(p.populacao), (p.estacao ?? "—") + " · " + valor(p.chuva_acumulada_24h, " mm"),
    p.simulada ? "Simulada" : "SGB"
  ]);
  tabela("linhas-riscos", linhas, "Sem áreas cadastradas em municípios em alerta nesta referência.", 6);
  $("populacao-risco").textContent = valor(resumo.populacao_com_areas) +
    " habitantes nos municípios em alerta com setores mapeados. Contagem da população municipal, uma vez por município.";
}

function localizarRisco(p) {
  const camada = estado.feicoesRisco.get(p.id);
  if (!camada) return;
  trocarCamada(p.tipo, true);
  $("titulo-mapa").scrollIntoView({ block: "start" });
  mapa.fitBounds(camada.getBounds(), { padding: [34, 34], maxZoom: 15 });
  camada.openPopup();
}

function renderRanking() {
  if (!estado.rankingCompleto) return;
  const busca = textoBusca($("busca-ranking").value);
  const estacoes = estado.rankingCompleto.filter(r =>
    textoBusca(r.nome).includes(busca) || textoBusca(r.municipio).includes(busca)
  );
  const linhas = estacoes.map(r => [
    r.posicao ?? "—", r.nome + " · " + r.codigo, r.municipio,
    r.chuva_mm === null && r.parcial_mm !== null ? valor(r.parcial_mm, " mm (parcial)") : valor(r.chuva_mm, " mm"),
    r.validas + "/" + r.esperadas + (r.validas < r.esperadas ? " · incompleta" : " · completa")
  ]);
  const vazio = busca ? "Nenhuma estação ou município corresponde à busca." : "Nenhuma estação cadastrada.";
  tabela("linhas-ranking", linhas, vazio, 5);
}

async function atualizarRanking() {
  if (!estado.referencia) return;
  estado.ranking?.abort();
  const consulta = new AbortController();
  estado.ranking = consulta;
  estado.rankingCompleto = null;
  const horas = document.querySelector('input[name="janela"]:checked').value;
  tabela("linhas-ranking", [], "Consultando ranking…", 5);
  try {
    const linhas = await api("/precipitacao/ranking", { referencia: estado.referencia, horas }, { signal: consulta.signal });
    if (consulta.signal.aborted) return;
    estado.rankingCompleto = linhas;
    renderRanking();
  } catch (erro) {
    if (!consulta.signal.aborted) tabela("linhas-ranking", [], erro.message, 5);
  }
}

function renderResumo(resumo) {
  for (const campo of totalCampos) $("total-" + campo).textContent = valor(resumo[campo]);
  for (const campo of ["normal", "atencao", "alerta"]) $("legenda-" + campo).textContent = valor(resumo[campo]);
}

async function atualizar(referencia) {
  if (!referencia || $("atualizar").disabled) return;
  const ref = new Date(referencia);
  const { inicio, fim } = estado.disponibilidade;
  if (ref < new Date(inicio) || ref > new Date(fim)) {
    mensagem($("status"), "Escolha um instante entre " + datas.format(new Date(inicio)) + " e " +
      datas.format(new Date(fim)) + " (Brasília).", true);
    return;
  }
  $("atualizar").disabled = true;
  $("tentar").hidden = true;
  mensagem($("status"), "Calculando precipitação e classificando os municípios…");
  try {
    await api("/alertas/gerar", {}, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ referencia })
    });
    const q = { referencia };
    const [resumo, alertas, riscos, chuva] = await Promise.all([
      api("/dashboard/resumo", q), api("/alertas", q), api("/areas-de-risco/em-alerta", q),
      api("/precipitacao/acumulada", q)
    ]);
    estado.referencia = referencia;
    estado.alertas = alertas;
    estado.porMunicipio = new Map(alertas.map(a => [a.codigo_ibge, a]));
    estado.chuva = new Map(chuva.map(c => [c.codigo, c]));
    renderResumo(resumo);
    renderMunicipios();
    renderRiscos(riscos, resumo);
    mapa.closePopup();
    estado.camadas.municipios.setStyle(corMunicipio);
    for (const tipo of Object.keys(tipos)) estado.camadas[tipo].setStyle(corRisco);
    $("referencia-aplicada").textContent = "Análise de " + datas.format(ref) + " · Horário de Brasília";
    mensagem($("status"), "Série disponível de " + datas.format(new Date(inicio)) + " a " + datas.format(new Date(fim)) + " · Brasília");
    await atualizarRanking();
  } catch (erro) {
    mensagem($("status"), erro.message + (estado.referencia ? " O mapa mantém a referência exibida." : ""), true);
    if (!estado.referencia) estadoVazio("Análise indisponível.");
    $("tentar").hidden = false;
  } finally {
    $("atualizar").disabled = false;
  }
}

function estadoVazio(motivo) {
  tabela("linhas-ranking", [], motivo, 5);
  tabela("linhas-municipios", [], motivo, 7);
  tabela("linhas-riscos", [], motivo, 6);
}

async function iniciar() {
  $("tentar").hidden = true;
  mensagem($("status"), "Consultando o banco e carregando o mapa…");
  try {
    const [disp, municipios, estacoes, riscos] = await Promise.all([
      api("/dados/disponibilidade"), api("/municipios"), api("/estacoes"), api("/areas-de-risco")
    ]);
    estado.disponibilidade = disp;
    renderResumo(disp);
    montarCamadas(municipios, estacoes, riscos);
    if (!disp.referencia_inicial) {
      mensagem($("status"), "Sem leituras meteorológicas importadas.");
      estadoVazio("Sem leituras meteorológicas importadas.");
      return;
    }
    $("data").min = dataLocal(disp.inicio).slice(0, 10);
    $("data").max = dataLocal(disp.fim).slice(0, 10);
    const [data, hora] = dataLocal(disp.referencia_inicial).split("T");
    $("data").value = data;
    $("hora").value = hora;
    $("atualizar").disabled = false;
    await atualizar(disp.referencia_inicial);
  } catch (erro) {
    estado.disponibilidade = null;
    mensagem($("status"), erro.message, true);
    estadoVazio("Dados do banco indisponíveis.");
    $("tentar").hidden = false;
  }
}

function modoRaio(ativo) {
  $("modo-raio").setAttribute("aria-pressed", String(ativo));
  $("modo-raio").textContent = ativo ? "Cancelar seleção" : "Selecionar ponto";
  $("mapa").classList.toggle("modo-raio", ativo);
  mensagem($("resultado-raio"), ativo ? "Clique no ponto de origem no mapa." : "Escolha um ponto para consultar as estações próximas.");
}

async function consultarRaio() {
  const entrada = $("distancia");
  if (!estado.ponto || !entrada.reportValidity() || entrada.value === "") return;
  estado.buscaRaio?.abort();
  const consulta = new AbortController();
  estado.buscaRaio = consulta;
  const { lat, lng } = estado.ponto;
  const raio = Number(entrada.value);
  grupos.raio.clearLayers();
  $("lista-raio").replaceChildren();
  $("limpar-raio").hidden = false;
  L.circle(estado.ponto, { radius: raio * 1000, color: "#2261a1", weight: 2, fillOpacity: .10, interactive: false }).addTo(grupos.raio);
  L.circleMarker(estado.ponto, { radius: 4, color: "#2261a1", fillOpacity: 1, interactive: false }).addTo(grupos.raio);
  mensagem($("resultado-raio"), "Buscando estações no raio…");
  try {
    const locais = await api("/estacoes/raio", { latitude: lat, longitude: lng, raio_km: raio }, { signal: consulta.signal });
    if (consulta.signal.aborted) return;
    mensagem($("resultado-raio"), valor(locais.length) + (locais.length === 1 ? " estação" : " estações") +
      " em " + valor(raio, " km") + " de " + lat.toFixed(4) + ", " + lng.toFixed(4) + ".");
    for (const p of locais) {
      L.circleMarker([p.latitude, p.longitude], {
        pane: "estacoes", radius: 10, color: "#174d9a", weight: 2.2, fillOpacity: 0, interactive: false
      }).addTo(grupos.raio);
      const item = elemento("li");
      item.append(elemento("span", p.nome + " · " + p.codigo), elemento("strong", valor(p.distancia_km, " km")));
      $("lista-raio").append(item);
    }
  } catch (erro) {
    if (!consulta.signal.aborted) mensagem($("resultado-raio"), erro.message, true);
  }
}

function abrirLeituras(p) {
  const fim = estado.referencia ?? estado.disponibilidade?.fim;
  if (!fim) return;
  const inicio = new Date(new Date(fim).getTime() - 23 * 3600000).toISOString();
  estado.relatorio = { codigo: p.codigo, proxima: null };
  $("titulo-leituras").textContent = p.nome + " · " + p.codigo;
  $("leituras-inicio").value = dataLocal(inicio);
  $("leituras-fim").value = dataLocal(fim);
  $("leituras-dialogo").showModal();
  atualizarLeituras(false);
}

async function atualizarLeituras(proxima) {
  if (!$("form-leituras").reportValidity()) return;
  estado.consultaLeituras?.abort();
  const consulta = new AbortController();
  estado.consultaLeituras = consulta;
  const r = estado.relatorio;
  const inicio = isoBrasilia($("leituras-inicio").value);
  const fim = isoBrasilia($("leituras-fim").value);
  const parametros = proxima ? { ...r.parametros, antes_de: r.proxima } : { inicio, fim, limite: 48 };
  r.parametros = { ...parametros };
  $("mais-leituras").hidden = true;
  if (!proxima) $("linhas-leituras").replaceChildren();
  mensagem($("status-leituras"), "Consultando as medições…");
  try {
    const resultado = await api("/estacoes/" + r.codigo + "/leituras", parametros, { signal: consulta.signal });
    if (consulta.signal.aborted) return;
    r.proxima = resultado.proxima_pagina_antes_de;
    tabela("linhas-leituras", resultado.leituras.map(l => [
      datas.format(new Date(l.data_hora)), valor(l.temperatura, " °C"), valor(l.umidade, "%"),
      valor(l.chuva_mm, " mm"), valor(l.velocidade_vento, " m/s"), valor(l.pressao, " hPa")
    ]), "Sem leituras no intervalo.", 6, proxima);
    mensagem($("status-leituras"), "Traços indicam medições ausentes.");
    $("mais-leituras").hidden = !r.proxima;
  } catch (erro) {
    if (!consulta.signal.aborted) mensagem($("status-leituras"), erro.message, true);
  }
}

function submeterReferencia() {
  if (!$("referencia").reportValidity()) return;
  return atualizar(isoBrasilia($("data").value + "T" + $("hora").value));
}

$("referencia").addEventListener("submit", ev => { ev.preventDefault(); submeterReferencia(); });
$("tentar").addEventListener("click", () => estado.disponibilidade ? submeterReferencia() : iniciar());
$("ajustar-mapa").addEventListener("click", ajustarMapa);
$("filtro-nivel").addEventListener("change", () => { if (estado.referencia) renderMunicipios(); });
$("busca-municipios").addEventListener("input", () => { if (estado.referencia) renderMunicipios(); });
$("busca-ranking").addEventListener("input", renderRanking);
for (const radio of document.querySelectorAll('input[name="janela"]')) radio.addEventListener("change", atualizarRanking);
for (const nome of ["municipios", "estacoes", ...Object.keys(tipos)]) {
  $("camada-" + nome).addEventListener("change", ev => trocarCamada(nome, ev.target.checked));
}
$("modo-raio").addEventListener("click", () => {
  if ($("distancia").reportValidity()) modoRaio($("modo-raio").getAttribute("aria-pressed") !== "true");
});
$("distancia").addEventListener("change", consultarRaio);
$("limpar-raio").addEventListener("click", () => {
  estado.buscaRaio?.abort();
  estado.ponto = null;
  grupos.raio.clearLayers();
  $("lista-raio").replaceChildren();
  $("limpar-raio").hidden = true;
  modoRaio(false);
});
mapa.getContainer().addEventListener("click", evento => {
  if ($("modo-raio").getAttribute("aria-pressed") !== "true") return;
  if (evento.target.closest(".leaflet-control, .leaflet-popup") || mapa.dragging.moved()) return;
  evento.stopPropagation();
  mapa.closePopup();
  estado.ponto = mapa.mouseEventToLatLng(evento).wrap();
  modoRaio(false);
  consultarRaio();
}, true);
$("form-leituras").addEventListener("submit", ev => { ev.preventDefault(); atualizarLeituras(false); });
$("mais-leituras").addEventListener("click", () => atualizarLeituras(true));
$("leituras-dialogo").addEventListener("close", () => estado.consultaLeituras?.abort());

iniciar();
