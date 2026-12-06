"""Testes das ferramentas MCP: nomes, metadados, layout da resposta e erros."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from jurisprudencia_cjf_mcp import formatacao, server
from jurisprudencia_cjf_mcp.client import CJFClient, Config

FIX = Path(__file__).parent / "fixtures"
PESQUISAR = json.loads((FIX / "pesquisar_trf1.json").read_text(encoding="utf-8"))
SEMANTICA = json.loads((FIX / "semantica_trf1.json").read_text(encoding="utf-8"))
VAZIO = {"results": {"total": {"value": 0, "relation": "eq"}, "hits": []}, "aggregations": {}}

ESPERADAS = {
    "buscar_jurisprudencia_cjf",
    "busca_semantica_cjf",
    "ler_decisao_cjf",
    "buscar_similares_cjf",
    "verificar_citacao_cjf",
    "listar_tribunais_cjf",
}


def _cliente(resposta, chamadas=None, **cfg):
    def responder(request):
        if chamadas is not None:
            chamadas.append(request)
        return resposta(request) if callable(resposta) else resposta

    config = Config(intervalo_s=0, variacao_s=0, **cfg)
    return CJFClient(backend="httpx", transport=httpx.MockTransport(responder), config=config)


@pytest.fixture
def usar(monkeypatch):
    def _usar(resposta, chamadas=None, **cfg):
        monkeypatch.setattr(server, "_client", _cliente(resposta, chamadas, **cfg))

    return _usar


def _txt(r):
    return r.content[0].text


async def test_nomes_titulos_e_anotacoes():
    tools = {t.name: t for t in await server.mcp.list_tools()}
    assert set(tools) == ESPERADAS
    for nome, t in tools.items():
        assert nome.endswith("_cjf")
        assert t.title and len(t.description or "") > 40, nome
        a = t.annotations
        assert (a.readOnlyHint, a.openWorldHint, a.idempotentHint) == (True, True, True), nome
    assert "ADJ" in tools["buscar_jurisprudencia_cjf"].description
    assert "150" in tools["busca_semantica_cjf"].description


async def test_parametros_no_padrao_comum():
    tools = {t.name: t for t in await server.mcp.list_tools()}
    props = tools["buscar_jurisprudencia_cjf"].inputSchema["properties"]
    for p in ("termo", "tipo", "data_inicio", "data_fim", "numero_processo", "ordenacao", "pagina",
              "resultados_por_pagina", "contagens", "modo", "tamanho_maximo_ementa", "classes",
              "orgaos_julgadores", "magistrados"):
        assert p in props, p
    for antigo in ("query", "limite", "incluir_estatisticas", "relatores"):
        assert antigo not in props
    assert props["tamanho_maximo_ementa"]["default"] == 4000
    assert "descricao" in tools["busca_semantica_cjf"].inputSchema["properties"]


async def test_instrucoes_do_servidor():
    instr = server.mcp.instructions
    for trecho in ("Sem deduções", "Filtros só a pedido", "Fora do portal (conhecimento do Claude, conferir)",
                   "Análise do Claude (não consta do portal)", "verificar_citacao_cjf", "espaço entre palavras = E"):
        assert trecho in instr, trecho


async def test_cabecalho_filtros_sintaxe_e_lembrete(usar):
    usar(httpx.Response(200, json=PESQUISAR))
    r = await server.buscar_jurisprudencia_cjf("desapropriação ADJ indireta", resultados_por_pagina=2)
    assert not r.isError
    linhas = _txt(r).split("\n")
    assert linhas[0].startswith("**4153 julgado(s) encontrado(s)** no portal da Jurisprudência Unificada do CJF.")
    assert "Mostrando 1 a 2 (página 1 de 2077)." in linhas[0]
    assert linhas[1].startswith("Consulta ao portal:")
    t = _txt(r)
    assert 'Tribunal: TRF1 (padrão do conector; peça "todos os tribunais" para ampliar)' in t
    assert "Termo pesquisado: desapropriação ADJ indireta." in t
    assert formatacao.SINTAXE_TEXTUAL in t
    assert "Fonte: Jurisprudência Unificada do CJF" in t and "Ver a busca no site:" in t
    assert t.rstrip().endswith(formatacao.LEMBRETE)
    # ordem: cabeçalho, filtros, sintaxe, fichas
    assert t.index("Termo pesquisado") < t.index("Neste portal") < t.index("### 1. Processo")


async def test_ficha_rotulos_na_ordem(usar):
    usar(httpx.Response(200, json=PESQUISAR))
    t = _txt(await server.buscar_jurisprudencia_cjf("x"))
    ficha = t[t.index("### 1."):t.index("### 2.")]
    rotulos = ["Tribunal", "Classe", "Tipo de documento", "Relator(a)", "Órgão julgador", "UF de origem",
               "Data do julgamento", "Data de publicação", "Citação oficial", "Ementa", "Inteiro teor", "id"]
    posicoes = [ficha.index(f"**{r}") for r in rotulos]
    assert posicoes == sorted(posicoes)
    assert "Relator(a) para o acórdão" not in ficha  # vazio: omitido


async def test_todos_os_tribunais_sem_filtros(usar):
    chamadas = []
    usar(httpx.Response(200, json=PESQUISAR), chamadas)
    t = _txt(await server.buscar_jurisprudencia_cjf("x", tribunais=["todos"]))
    assert "Sem filtros: busca em todo o portal." in t
    assert json.loads(chamadas[0].content)["filters"] == {}


async def test_politica_de_citacao(usar):
    usar(httpx.Response(200, json=PESQUISAR))
    t = _txt(await server.buscar_jurisprudencia_cjf("x"))
    assert (
        'Citação oficial (formato do botão "Copiar citação" do portal, transcrever literalmente):** '
        "(AG 0002957-87.1992.4.01.0000, Relator(a): JUIZ FERNANDO GONÇALVES, TRF 1ª Região - TERCEIRA TURMA, "
        "julgado em 23-03-1992, DJ 06/04/1992 PAG 08144.)"
    ) in t
    assert "ABNT pronta" not in t


async def test_zero_resultados_nao_manda_refazer(usar):
    usar(httpx.Response(200, json=VAZIO))
    r = await server.buscar_jurisprudencia_cjf("termo inexistente")
    t = _txt(r)
    assert not r.isError
    assert t.startswith("Nenhum julgado encontrado")
    assert "sem refazer a busca por conta própria" in t
    assert "busca_semantica_cjf" in t
    assert "antes de relatar" not in t
    assert 'Tribunal: TRF1 (padrão do conector' in t


async def test_total_aproximado(usar):
    usar(httpx.Response(200, json={"results": {"total": {"value": 10000, "relation": "gte"},
                                               "hits": PESQUISAR["results"]["hits"]}}))
    t = _txt(await server.buscar_jurisprudencia_cjf("x"))
    assert t.startswith("**Mais de 10000 julgados encontrados**")


async def test_semantica_recorte_150(usar):
    usar(httpx.Response(200, json=SEMANTICA))
    t = _txt(await server.busca_semantica_cjf("imóvel ocupado pelo DNIT"))
    assert "entre os 150 mais próximos" in t
    assert formatacao.SINTAXE_SEMANTICA in t
    assert "Descrição pesquisada: imóvel ocupado pelo DNIT." in t


async def test_contagens(usar):
    usar(httpx.Response(200, json=PESQUISAR))
    t = _txt(await server.buscar_jurisprudencia_cjf("x", contagens=True))
    assert "## Contagens do portal para toda a busca" in t
    assert "TRF1 (4153)" in t


async def test_modo_resumo_e_ementa_longa(usar):
    hit = json.loads(json.dumps(PESQUISAR["results"]["hits"][1]))
    hit["_source"]["EMENTA"] = "CABEÇALHO DA EMENTA.\n" + "meio " * 2000 + "\nIV. DISPOSITIVO\nRecurso provido. Valor de R$ 10.000,00."
    usar(httpx.Response(200, json={"results": {"total": {"value": 1, "relation": "eq"}, "hits": [hit]}}))
    t = _txt(await server.buscar_jurisprudencia_cjf("x", tamanho_maximo_ementa=1000))
    assert "omitidos pelo conector; o portal publica a ementa inteira" in t
    assert "R$ 10.000,00" in t  # o final (dispositivo e valores) é mantido
    r = _txt(await server.buscar_jurisprudencia_cjf("x", modo="resumo"))
    assert "CABEÇALHO DA EMENTA." in r and "IV. DISPOSITIVO" in r and "modo resumo" in r


async def test_datas_invalidas_e_invertidas(usar):
    chamadas = []
    usar(httpx.Response(200, json=PESQUISAR), chamadas)
    r = await server.buscar_jurisprudencia_cjf("x", data_inicio="31/02/2024")
    assert r.isError and "inexistente" in _txt(r)
    r = await server.buscar_jurisprudencia_cjf("x", data_inicio="01/01/2025", data_fim="01/01/2024")
    assert r.isError and "invertido" in _txt(r)
    assert chamadas == []


async def test_ponta_de_data_completada_e_mostrada(usar):
    chamadas = []
    usar(httpx.Response(200, json=PESQUISAR), chamadas)
    t = _txt(await server.buscar_jurisprudencia_cjf("x", data_fim="31-12-2020"))
    assert "Data de julgamento: de 01/01/1900 a 31/12/2020 (data inicial completada pelo conector)" in t
    corpo = json.loads(chamadas[0].content)
    assert (corpo["decision_date_start"], corpo["decision_date_end"]) == ("1900-01-01", "2020-12-31")


async def test_busca_sem_criterio():
    r = await server.buscar_jurisprudencia_cjf("")
    assert r.isError


async def test_erro_de_parametro_marcado_como_erro(usar):
    usar(httpx.Response(200, json=PESQUISAR))
    r = await server.buscar_jurisprudencia_cjf("x", tribunais=["TRF9"])
    assert r.isError and _txt(r).startswith("Parâmetro inválido")


async def test_bloqueio_vira_erro_com_horario(usar):
    usar(httpx.Response(403, text="negado"))
    r = await server.buscar_jurisprudencia_cjf("x")
    assert r.isError
    assert "horário de Brasília" in _txt(r)


async def test_ler_decisao_e_verificar(usar):
    um = {"results": {"total": {"value": 1, "relation": "eq"}, "hits": [PESQUISAR["results"]["hits"][1]]}}

    def rotas(request):
        if "/campo/" in request.url.path:
            return httpx.Response(200, json={"campo": "X", "texto": ""})
        return httpx.Response(200, json=um)

    usar(rotas)
    t = _txt(await server.ler_decisao_cjf("0002957-87.1992.4.01.0000"))
    assert t.startswith("## Processo 0002957-87.1992.4.01.0000")
    assert "Citação oficial" in t and "Inteiro teor:** o portal não fornece" in t
    v = _txt(await server.verificar_citacao_cjf("0002957-87.1992.4.01.0000", "o valor da causa corresponde ao da indenização pretendida"))
    assert "**Válido:** sim" in v and "**Campo onde achou:** ementa" in v
    assert "**Cobertura (textos de fato conferidos):** ementa" in v


async def test_listar_tribunais():
    t = _txt(await server.listar_tribunais_cjf())
    assert "**TRF1**" in t and "Padrão do conector: TRF1" in t
