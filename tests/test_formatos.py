"""Datas, corte de ementa e versão única."""
from __future__ import annotations

import json
import re
import tomllib
from datetime import date
from pathlib import Path

import pytest

from jurisprudencia_cjf_mcp import __version__
from jurisprudencia_cjf_mcp.models import hoje_em_brasilia, normalizar_data, periodo
from jurisprudencia_cjf_mcp.resumir import resumir, resumo_ementa

RAIZ = Path(__file__).parent.parent


@pytest.mark.parametrize("valor", ["05/03/2024", "5/3/2024", "05-03-2024", "2024-03-05"])
def test_formatos_de_data_aceitos(valor):
    assert normalizar_data(valor) == date(2024, 3, 5)


@pytest.mark.parametrize("valor", ["31/02/2024", "29/02/2023", "00/01/2024", "2024-13-01"])
def test_data_inexistente(valor):
    with pytest.raises(ValueError, match="inexistente"):
        normalizar_data(valor)


@pytest.mark.parametrize("valor", ["2024/01/01", "ontem", "05.03.24"])
def test_data_em_formato_invalido(valor):
    with pytest.raises(ValueError, match="inválida"):
        normalizar_data(valor)


def test_periodo():
    assert periodo("", "") is None
    assert periodo("01/01/2024", "") == (date(2024, 1, 1), hoje_em_brasilia())
    assert periodo("", "31/12/2020") == (date(1900, 1, 1), date(2020, 12, 31))
    with pytest.raises(ValueError, match="invertido"):
        periodo("02/01/2024", "01/01/2024")


def test_corte_mantem_comeco_e_final():
    texto = "INICIO " + "x" * 9000 + " FINAL"
    r = resumir(texto, 1000)
    assert r.startswith("INICIO") and r.endswith("FINAL")
    antes, depois = r.split("\n", 1)[0], r.rsplit("\n", 1)[1]
    assert abs(len(antes) - 600) < 5 and abs(len(depois) - 400) < 5
    assert re.search(r"\[… \d+ caracteres do meio da ementa omitidos pelo conector", r)
    assert resumir("curta", 1000) == "curta"


def test_resumo_pega_dispositivo():
    texto = "DIREITO ADMINISTRATIVO. DESAPROPRIAÇÃO.\nI. CASO\n" + "fatos " * 500 + "\nIV. DISPOSITIVO E TESE\nApelação provida."
    r = resumo_ementa(texto)
    assert r.startswith("DIREITO ADMINISTRATIVO. DESAPROPRIAÇÃO.")
    assert r.endswith("IV. DISPOSITIVO E TESE\nApelação provida.")
    assert "fatos fatos fatos fatos fatos fatos fatos" not in r


def test_versao_em_um_lugar_so():
    pyproject = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    versao = pyproject["project"]["version"]
    assert __version__ == versao
    manifesto = json.loads((RAIZ / "manifest.json").read_text(encoding="utf-8"))
    assert manifesto["version"] == versao
    changelog = (RAIZ / "CHANGELOG.md").read_text(encoding="utf-8")
    primeira = re.search(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.M)
    assert primeira and primeira.group(1) == versao


def test_manifesto_lista_as_ferramentas():
    import asyncio

    from jurisprudencia_cjf_mcp import server

    manifesto = json.loads((RAIZ / "manifest.json").read_text(encoding="utf-8"))
    nomes = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert {t["name"] for t in manifesto["tools"]} == nomes
