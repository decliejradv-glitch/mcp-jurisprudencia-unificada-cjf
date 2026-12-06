"""Testes do cliente com transporte simulado (sem acesso à rede)."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from jurisprudencia_cjf_mcp.client import CJFClient, ConsultaBloqueada, ConsultaFalhou
from jurisprudencia_cjf_mcp.models import Resultado, data_local, data_para_api, limpar_texto

FIX = Path(__file__).parent / "fixtures"
PESQUISAR = json.loads((FIX / "pesquisar_trf1.json").read_text(encoding="utf-8"))
SEMANTICA = json.loads((FIX / "semantica_trf1.json").read_text(encoding="utf-8"))

# corpo capturado do front-end do portal numa busca simples com filtro TRF1
CORPO_DO_PORTAL = {
    "query": "desapropriação indireta",
    "filters": {"TRIBUNAL": ["TRF1"]},
    "sort": [],
    "page_size": 10,
    "current_page": 1,
    "process_number": None,
    "decision_date_start": None,
    "decision_date_end": None,
    "date_type": "DATA_DECISAO",
    "rapporteurs": [],
    "revisors": [],
    "relator_convocado": "",
    "relator_acordaos": [],
    "ref_legislativa": "",
}


class Gravador:
    """Transporte que registra as requisições e responde conforme rotas."""

    def __init__(self, rotas):
        self.rotas = rotas
        self.chamadas: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.chamadas.append(request)
        for trecho, resposta in self.rotas:
            if trecho in request.url.path:
                return resposta(request) if callable(resposta) else resposta
        return httpx.Response(404, json={"detail": "rota não simulada"})


def _cliente(rotas):
    g = Gravador(rotas)
    return CJFClient(backend="httpx", transport=httpx.MockTransport(g), intervalo=0), g


# ------------------------------------------------------------------ modelos


def test_corpo_identico_ao_do_portal():
    assert CJFClient.montar_corpo("desapropriação indireta", tribunais=["TRF1"]) == CORPO_DO_PORTAL


def test_corpo_com_filtros_e_ordenacao():
    c = CJFClient.montar_corpo(
        "x",
        tribunais=["trf1", "stj"],
        tipos=["acordao", "Decisão Monocrática"],
        orgaos_julgadores=["quarta turma"],
        classes=["ai"],
        ufs=["to"],
        relatores=["ney bello"],
        data_inicio="01/01/2024",
        data_fim="2024-12-31",
        tipo_data="publicacao",
        ordenacao="recentes",
        pagina=2,
        por_pagina=50,
    )
    assert c["filters"] == {
        "TRIBUNAL": ["TRF1", "STJ"],
        "TIPO_DOCUMENTO": ["ACÓRDÃO", "DECISÃO MONOCRÁTICA"],
        "ORGAO_JULGADOR": ["QUARTA TURMA"],
        "CLASSE": ["AI"],
        "UF": ["TO"],
    }
    assert c["sort"] == [{"field": "DATA_DECISAO", "order": "desc"}]
    assert c["decision_date_start"] == "2024-01-01"
    assert c["decision_date_end"] == "2024-12-31"
    assert c["date_type"] == "DATA_PUBLICACAO"
    assert c["rapporteurs"] == ["NEY BELLO"]
    assert (c["current_page"], c["page_size"]) == (2, 50)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"tribunais": ["TRF9"]},
        {"tipos": ["SENTENCA"]},
        {"ordenacao": "aleatoria"},
        {"tipo_data": "distribuicao"},
        {"por_pagina": 51},
        {"data_inicio": "2024/01/01"},
    ],
)
def test_corpo_rejeita_parametros_invalidos(kwargs):
    with pytest.raises(ValueError):
        CJFClient.montar_corpo("x", **kwargs)


def test_datas_respeitam_horario_de_verao():
    assert data_local("2026-11-19T03:00:00.000Z") == "19/11/2026"
    # época de horário de verão: meia-noite em Brasília = 02:00 UTC
    assert data_local("1991-12-12T02:00:00.000Z") == "12/12/1991"
    assert data_para_api("19/11/2026", "d") == "2026-11-19"


def test_limpar_texto_remove_marcacoes():
    assert limpar_texto('<mark class="search-hit">DESAPROPRIAÇÃO</mark>  INDIRETA') == "DESAPROPRIAÇÃO INDIRETA"
    assert limpar_texto("\n\nA\n\n\n\nB ") == "A\n\nB"


def test_parse_da_resposta():
    r = Resultado.da_resposta(PESQUISAR)
    assert (r.total, r.total_exato) == (4153, True)
    d = r.decisoes[0]
    assert d.numero == "1026464-33.2024.4.01.3300"
    assert d.tribunal == "TRF1"
    assert d.data_julgamento == "19/11/2026"
    assert d.ementa.startswith("DIREITO PROCESSUAL CIVIL")
    assert d.destaques == ["DESAPROPRIAÇÃO INDIRETA. VALOR DA CAUSA."]
    assert d.inteiro_teor == ""
    assert r.agregacoes["TRIBUNAL"][0] == {"valor": "TRF1", "quantidade": 4153}
    assert "DOCUMENTOS_SEM_TRIBUNAL" not in r.agregacoes


def test_total_aproximado():
    r = Resultado.da_resposta({"results": {"total": {"value": 10000, "relation": "gte"}, "hits": []}})
    assert (r.total, r.total_exato) == (10000, False)


def test_citacao_abnt():
    d = Resultado.da_resposta(PESQUISAR).decisoes[0]
    assert d.citacao_abnt() == (
        "BRASIL. Tribunal Regional Federal da 1ª Região (Terceira Turma). "
        "Apelação Civel 1026464-33.2024.4.01.3300. "
        "Relator(a): Juíza Federal Olivia Merlin Silva (conv.). "
        "Julgado em 19/11/2026. Publicação: PJe 19/11/2026 PAG."
    )


# ------------------------------------------------------------------ cliente


async def test_pesquisar_envia_post_json():
    c, g = _cliente([("/pesquisar", httpx.Response(200, json=PESQUISAR))])
    r = await c.pesquisar("desapropriação indireta", tribunais=["TRF1"])
    req = g.chamadas[0]
    assert req.method == "POST"
    assert req.url.path == "/api/jurisprudencia/pesquisar"
    assert json.loads(req.content) == CORPO_DO_PORTAL
    assert req.headers["content-type"] == "application/json"
    assert len(r.decisoes) == 2


async def test_semantica_usa_endpoint_proprio():
    c, g = _cliente([("/pesquisa-semantica", httpx.Response(200, json=SEMANTICA))])
    r = await c.pesquisar_semantica("imóvel ocupado pelo DNIT sem indenização", tribunais=["TRF1"])
    assert g.chamadas[0].url.path == "/api/jurisprudencia/pesquisa-semantica"
    assert r.limite_semantico == 150
    with pytest.raises(ValueError):
        await c.pesquisar_semantica("   ")


async def test_ler_decisao_por_numero_completa_campos():
    doc_id = PESQUISAR["results"]["hits"][0]["_id"]
    um = {"results": {"total": {"value": 1, "relation": "eq"}, "hits": [PESQUISAR["results"]["hits"][0]]}}

    def campo(request):
        nome = request.url.path.rsplit("/", 1)[-1]
        textos = {"ementa": "EMENTA INTEGRAL.", "decisao": "Dispositivo integral sem corte.", "inteiro_teor": ""}
        return httpx.Response(200, json={"campo": nome.upper(), "texto": textos[nome]})

    c, g = _cliente([("/campo/", campo), ("/pesquisar", httpx.Response(200, json=um))])
    d = await c.ler_decisao("10264643320244013300")
    corpo = json.loads(g.chamadas[0].content)
    assert corpo["process_number"] == "10264643320244013300"
    assert corpo["query"] == ""
    assert d.doc_id == doc_id
    assert d.ementa == "EMENTA INTEGRAL."
    assert d.decisao == "Dispositivo integral sem corte."
    assert d.decisao_truncada is False
    caminhos = [r.url.path for r in g.chamadas[1:]]
    assert caminhos == [f"/api/jurisprudencia/documento/{doc_id}/campo/{c}" for c in ("ementa", "decisao", "inteiro_teor")]


async def test_ler_decisao_por_doc_id():
    hit = SEMANTICA["results"]["hits"][0]
    um = {"results": {"total": {"value": 1, "relation": "eq"}, "hits": [hit]}}
    c, g = _cliente([
        ("/campo/", httpx.Response(200, json={"campo": "X", "texto": ""})),
        ("/documento/", httpx.Response(200, json=um)),
    ])
    d = await c.ler_decisao(hit["_id"], incluir_inteiro_teor=False)
    assert g.chamadas[0].url.path == f"/api/jurisprudencia/documento/{hit['_id']}"
    assert d.numero == "0000081-02.2006.4.01.3806"
    assert d.data_julgamento == "12/12/1991"


async def test_verificar_citacao():
    um = {"results": {"total": {"value": 1, "relation": "eq"}, "hits": [PESQUISAR["results"]["hits"][1]]}}
    c, _ = _cliente([
        ("/campo/", httpx.Response(200, json={"campo": "X", "texto": ""})),
        ("/pesquisar", httpx.Response(200, json=um)),
    ])
    ok = await c.verificar_citacao(
        "0002957-87.1992.4.01.0000",
        "na desapropriacao indireta, o valor   da causa corresponde ao da indenizacao pretendida",
    )
    assert ok["valido"] is True and ok["campo"] == "ementa"
    ruim = await c.verificar_citacao("0002957-87.1992.4.01.0000", "o valor da causa é livre")
    assert ruim["valido"] is False
    assert "NÃO encontrado" in ruim["motivo"]


async def test_numero_curto_e_rejeitado():
    c, _ = _cliente([])
    with pytest.raises(ValueError):
        await c.ler_decisao("123")


async def test_pagina_html_vira_bloqueio():
    html = httpx.Response(200, text="<html><script>TSPD</script></html>", headers={"content-type": "text/html"})
    c, _ = _cliente([("/pesquisar", html)])
    with pytest.raises(ConsultaBloqueada):
        await c.pesquisar("x", tribunais=["TRF1"])


async def test_http_erro():
    c, _ = _cliente([("/pesquisar", httpx.Response(503, text="indisponível"))])
    with pytest.raises(ConsultaFalhou, match="503"):
        await c.pesquisar("x", tribunais=["TRF1"])


async def test_similares():
    c, g = _cliente([("/similar/", httpx.Response(200, json=PESQUISAR))])
    docs = await c.similares("abc", limite=1)
    assert g.chamadas[0].url.path == "/api/jurisprudencia/similar/abc"
    assert len(docs) == 1
