"""Encurtamento de ementas longas (padrão comum v1, item 5).

Quem corta é sempre o conector, nunca o portal. O corte mantém o começo
(ementa-síntese) e o final (dispositivo, tese, valores), na proporção
aproximada de 60/40, e deixa um aviso no ponto do corte.
"""
from __future__ import annotations

import re

TAMANHO_PADRAO = 4000
TAMANHO_MINIMO = 100
TAMANHO_MAXIMO = 8000


def _aviso(omitidos: int, ferramenta: str) -> str:
    return (
        f"[… {omitidos} caracteres do meio da ementa omitidos pelo conector; o portal publica "
        f"a ementa inteira. Use {ferramenta} ou aumente tamanho_maximo_ementa …]"
    )


def resumir(texto: str, maximo: int = TAMANHO_PADRAO, ferramenta: str = "ler_decisao_cjf") -> str:
    """Mantém ~60% do começo e ~40% do final quando o texto passa de `maximo`."""
    texto = texto or ""
    if len(texto) <= maximo:
        return texto
    fim = int(maximo * 0.4)
    inicio = maximo - fim
    omitidos = len(texto) - inicio - fim
    return f"{texto[:inicio].rstrip()}\n{_aviso(omitidos, ferramenta)}\n{texto[len(texto) - fim:].lstrip()}"


_MARCADOR_FINAL = re.compile(
    r"(?:^|\n)\s*(?:[IVX]+\s*[.\-–)]\s*)?(?:DISPOSITIVO|TESE(?:S)? DE JULGAMENTO|TESE)\b",
    re.IGNORECASE,
)


def resumo_ementa(texto: str, maximo_final: int = 1500, ferramenta: str = "ler_decisao_cjf") -> str:
    """Modo "resumo": cabeçalho da ementa e o trecho a partir de DISPOSITIVO/TESE
    (ou os últimos ~800 caracteres). Só recorta o texto publicado; não reescreve."""
    texto = (texto or "").strip()
    if not texto:
        return ""
    linhas = [ln.strip() for ln in texto.split("\n") if ln.strip()]
    cabecalho = linhas[0][:1200]
    m = _MARCADOR_FINAL.search(texto, len(cabecalho))
    final = texto[m.start():].strip() if m else texto[max(0, len(texto) - 800):].strip()
    if len(final) > maximo_final:
        final = final[:maximo_final].rstrip() + " […]"
    if not final or texto.find(final[:60]) <= len(cabecalho):
        # texto curto ou sem parte final distinta: usa o corte padrão
        return resumir(texto, 1200 + maximo_final, ferramenta)
    return (
        f"{cabecalho}\n[… trecho omitido pelo conector no modo resumo; use {ferramenta} "
        f"para ler a ementa inteira …]\n{final}"
    )
