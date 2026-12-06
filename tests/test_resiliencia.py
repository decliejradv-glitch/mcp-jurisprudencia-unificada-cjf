"""Cache, fila, orçamento, disjuntor e prazos (padrão comum v1, item 8)."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import httpx
import pytest

from jurisprudencia_cjf_mcp.client import (
    CJFClient,
    Config,
    ConsultaBloqueada,
    LimiteAtingido,
    PrazoEsgotado,
)

FIX = Path(__file__).parent / "fixtures"
PESQUISAR = json.loads((FIX / "pesquisar_trf1.json").read_text(encoding="utf-8"))


def _cliente(handler, **cfg):
    chamadas: list[httpx.Request] = []

    async def responder(request):
        chamadas.append(request)
        r = handler(request)
        return await r if asyncio.iscoroutine(r) else r

    base = dict(intervalo_s=0, variacao_s=0)
    base.update(cfg)
    c = CJFClient(backend="httpx", transport=httpx.MockTransport(responder), config=Config(**base))
    return c, chamadas


async def test_cache_reaproveita_a_mesma_busca():
    c, chamadas = _cliente(lambda r: httpx.Response(200, json=PESQUISAR))
    a = await c.pesquisar("x", tribunais=["TRF1"])
    b = await c.pesquisar("x", tribunais=["trf1"])  # mesma chave normalizada
    assert len(chamadas) == 1
    assert a.tempo_s is not None and b.tempo_s is None
    await c.pesquisar("y", tribunais=["TRF1"])
    assert len(chamadas) == 2


async def test_cache_expira_e_tem_limite():
    c, chamadas = _cliente(lambda r: httpx.Response(200, json=PESQUISAR), validade_cache_s=0.05, itens_cache=2)
    await c.pesquisar("x")
    await asyncio.sleep(0.06)
    await c.pesquisar("x")
    assert len(chamadas) == 2
    await c.pesquisar("y")
    await c.pesquisar("z")
    assert len(c._cache) == 2


async def test_fila_uma_requisicao_por_vez_com_intervalo():
    em_andamento = 0
    maximo = 0
    horarios: list[float] = []

    async def lento(request):
        nonlocal em_andamento, maximo
        em_andamento += 1
        maximo = max(maximo, em_andamento)
        horarios.append(time.monotonic())
        await asyncio.sleep(0.02)
        em_andamento -= 1
        return httpx.Response(200, json=PESQUISAR)

    c, chamadas = _cliente(lento, intervalo_s=0.1)
    await asyncio.gather(*(c.pesquisar(t) for t in ("a", "b", "c")))
    assert maximo == 1
    assert len(chamadas) == 3
    assert all(b - a >= 0.1 for a, b in zip(horarios, horarios[1:]))


async def test_orcamento_responde_na_hora_sem_consultar():
    c, chamadas = _cliente(lambda r: httpx.Response(200, json=PESQUISAR), orcamento=2, janela_s=60)
    await c.pesquisar("a")
    await c.pesquisar("b")
    with pytest.raises(LimiteAtingido, match="Tente de novo em"):
        await c.pesquisar("c")
    assert len(chamadas) == 2
    await c.pesquisar("a")  # do cache: não conta no orçamento
    assert len(chamadas) == 2


@pytest.mark.parametrize(
    "resposta",
    [
        httpx.Response(403, text="negado"),
        httpx.Response(429, text="devagar"),
        httpx.Response(200, text="<html>TSPD</html>", headers={"content-type": "text/html"}),
    ],
)
async def test_disjuntor_para_de_consultar(resposta):
    c, chamadas = _cliente(lambda r: resposta, pausa_bloqueio_min=10)
    with pytest.raises(ConsultaBloqueada, match="horário de Brasília"):
        await c.pesquisar("a")
    assert c.bloqueado_ate() is not None
    with pytest.raises(ConsultaBloqueada):
        await c.pesquisar("b")
    assert len(chamadas) == 1


async def test_prazo_total_interrompe_requisicao_lenta():
    async def lento(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json=PESQUISAR)

    c, _ = _cliente(lento)
    t0 = time.monotonic()
    with pytest.raises(PrazoEsgotado):
        with c.prazo(2):
            await c.pesquisar("a")
    assert time.monotonic() - t0 < 3


async def test_ler_decisao_devolve_o_que_leu_quando_o_prazo_acaba():
    um = {"results": {"total": {"value": 1, "relation": "eq"}, "hits": [PESQUISAR["results"]["hits"][1]]}}

    async def rotas(request):
        caminho = request.url.path
        if caminho.endswith("/campo/inteiro_teor"):
            await asyncio.sleep(5)
            return httpx.Response(200, json={"texto": "nunca chega"})
        if "/campo/" in caminho:
            return httpx.Response(200, json={"texto": "Texto integral."})
        return httpx.Response(200, json=um)

    c, _ = _cliente(rotas)
    with c.prazo(2.5):
        d = await c.ler_decisao("0002957-87.1992.4.01.0000")
    assert d.ementa == "Texto integral." and d.decisao == "Texto integral."
    assert d.inteiro_teor == ""
    assert any("inteiro teor" in a for a in d.avisos)


async def test_verificar_citacao_para_no_primeiro_achado():
    um = {"results": {"total": {"value": 1, "relation": "eq"}, "hits": [PESQUISAR["results"]["hits"][1]]}}

    def rotas(request):
        if request.url.path.endswith("/campo/ementa"):
            return httpx.Response(200, json={"texto": "NA DESAPROPRIAÇÃO INDIRETA, O VALOR DA CAUSA."})
        if "/campo/" in request.url.path:
            raise AssertionError("não deveria ler outros campos")
        return httpx.Response(200, json=um)

    c, chamadas = _cliente(rotas)
    r = await c.verificar_citacao("0002957-87.1992.4.01.0000", "na desapropriacao indireta, o valor da causa")
    assert r["valido"] and r["campo"] == "ementa" and r["conferidos"] == ["ementa"]
    assert len(chamadas) == 2


async def test_verificar_citacao_nao_tolera_troca_de_palavra():
    um = {"results": {"total": {"value": 1, "relation": "eq"}, "hits": [PESQUISAR["results"]["hits"][1]]}}

    def rotas(request):
        if request.url.path.endswith("/campo/ementa"):
            return httpx.Response(200, json={"texto": "O valor da causa corresponde ao da indenização."})
        if request.url.path.endswith("/campo/decisao"):
            return httpx.Response(200, json={"texto": "Agravo provido."})
        if "/campo/" in request.url.path:
            return httpx.Response(200, json={"texto": ""})
        return httpx.Response(200, json=um)

    c, _ = _cliente(rotas)
    r = await c.verificar_citacao("0002957-87.1992.4.01.0000", "o valor da causa equivale ao da indenização")
    assert not r["valido"]
    assert r["conferidos"] == ["ementa", "dispositivo"]
    assert r["sem_texto_no_portal"] == ["inteiro teor"]


def test_configuracao_por_ambiente(monkeypatch):
    monkeypatch.setenv("CJF_ORCAMENTO", "7")
    monkeypatch.setenv("CJF_JANELA_S", "30")
    monkeypatch.setenv("CJF_PAUSA_BLOQUEIO_MIN", "2,5")
    monkeypatch.setenv("CJF_TIMEOUT_S", "12")
    monkeypatch.setenv("CJF_PRAZO_TOTAL_S", "90")  # limitado a 55
    c = Config.do_ambiente()
    assert (c.orcamento, c.janela_s, c.pausa_bloqueio_min, c.timeout_s, c.prazo_total_s) == (7, 30, 2.5, 12, 55)
    assert Config().prazo_total_s < 60 and Config().timeout_s <= 20
