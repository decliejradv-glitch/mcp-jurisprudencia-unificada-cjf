"""Testes do registro das ferramentas MCP e da formatação das respostas."""
from __future__ import annotations

import json
from pathlib import Path

import httpx

from jurisprudencia_cjf_mcp import server
from jurisprudencia_cjf_mcp.client import CJFClient

FIX = Path(__file__).parent / "fixtures"
PESQUISAR = json.loads((FIX / "pesquisar_trf1.json").read_text(encoding="utf-8"))

ESPERADAS = {
    "buscar_jurisprudencia",
    "busca_semantica",
    "ler_decisao",
    "buscar_similares",
    "verificar_citacao",
    "listar_tribunais",
}


async def test_ferramentas_registradas_com_descricao():
    tools = {t.name: t for t in await server.mcp.list_tools()}
    assert ESPERADAS <= set(tools)
    for nome in ESPERADAS:
        assert len(tools[nome].description or "") > 40, nome
    assert "ADJ" in tools["buscar_jurisprudencia"].description
    assert "150" in tools["busca_semantica"].description


async def test_busca_formatada(monkeypatch):
    transporte = httpx.MockTransport(lambda r: httpx.Response(200, json=PESQUISAR))
    monkeypatch.setattr(server, "_client", CJFClient(backend="httpx", transport=transporte, intervalo=0))
    out = await server.buscar_jurisprudencia("desapropriação indireta", incluir_estatisticas=True)
    assert out["total_no_servidor"] == 4153
    assert out["tribunais"] == ["TRF1"]
    assert out["resultados"][0]["numero"] == "1026464-33.2024.4.01.3300"
    assert "estatisticas" in out


async def test_busca_sem_criterio():
    out = await server.buscar_jurisprudencia("")
    assert "erro" in out


async def test_erro_de_parametro_nao_quebra(monkeypatch):
    transporte = httpx.MockTransport(lambda r: httpx.Response(200, json=PESQUISAR))
    monkeypatch.setattr(server, "_client", CJFClient(backend="httpx", transport=transporte, intervalo=0))
    out = await server.buscar_jurisprudencia("x", tribunais=["TRF9"])
    assert out["erro"].startswith("Parâmetro inválido")
