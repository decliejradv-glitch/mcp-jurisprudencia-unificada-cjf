"""Servidor MCP da Jurisprudência Unificada do CJF (jurisprudencia.cjf.jus.br).

Ferramentas:
- buscar_jurisprudencia: busca textual com operadores e filtros
- busca_semantica: descreva o caso em linguagem natural
- ler_decisao: documento completo pelo número CNJ ou doc_id, com citação ABNT
- buscar_similares: precedentes semelhantes a um documento
- verificar_citacao: confere um trecho antes de citá-lo entre aspas
- listar_tribunais: códigos aceitos no filtro de tribunal
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Optional

from mcp.server.fastmcp import FastMCP

from jurisprudencia_cjf_mcp.client import (
    LIMITE_SEMANTICO,
    CJFClient,
    ConsultaBloqueada,
    ConsultaFalhou,
)
from jurisprudencia_cjf_mcp.models import TRIBUNAIS, Resultado

_client: Optional[CJFClient] = None
_client_lock = asyncio.Lock()


@asynccontextmanager
async def _ciclo_de_vida(_server: FastMCP):
    try:
        yield
    finally:
        if _client is not None:
            await _client.fechar()


mcp = FastMCP("jurisprudencia-cjf", lifespan=_ciclo_de_vida)


async def _get_client() -> CJFClient:
    global _client
    async with _client_lock:
        if _client is None:
            _client = CJFClient()
        return _client


def _erro(e: Exception) -> dict:
    if isinstance(e, ValueError):
        return {"erro": f"Parâmetro inválido: {e}. Corrija e tente de novo."}
    base = (
        "Falha ao consultar a Jurisprudência Unificada do CJF: "
        f"{e if isinstance(e, ConsultaFalhou) else f'{type(e).__name__}: {e}'}. "
    )
    if isinstance(e, ConsultaBloqueada):
        base += "O portal parece ter recusado o acesso automatizado; não insista em sequência. "
    return {"erro": base + "NÃO invente resultados — avise o usuário."}


def _formatar(res: Resultado, *, pagina: int, limite: int, estatisticas: bool, extra: dict) -> dict:
    itens = [d.resumo() for d in res.decisoes[:limite]]
    out: dict = {
        "resultados": itens,
        "total_retornado": len(itens),
        "total_no_servidor": res.total,
        "total_exato": res.total_exato,
        "pagina": pagina,
        "limite": limite,
        **extra,
    }
    if not res.total_exato:
        out["_nota_total"] = (
            f"O portal informa apenas 'mais de {res.total}'. Não afirme um número exato."
        )
    if estatisticas and res.agregacoes:
        out["estatisticas"] = {k: v[:15] for k, v in res.agregacoes.items()}
    if not itens:
        out["_aviso"] = (
            "ZERO RESULTADOS. Reformule (sinônimos com OU, variações da palavra, "
            "menos filtros ou busca_semantica) antes de relatar 'nada encontrado'."
        )
    return out


_DOC_FILTROS = """
    Filtros (todos opcionais e combináveis):
        tribunais: lista de códigos — "TRF1" (padrão), "TRF2"…"TRF6", "STJ",
            "STF", "TNU", "JEF1", "CJF". Lista vazia [] = todos os tribunais.
        tipos: "ACORDAO", "DECISAO_MONOCRATICA" e/ou "SUMULA".
        orgaos_julgadores: ex. ["QUARTA TURMA"], ["CORTE ESPECIAL"].
        classes: siglas, ex. ["AC", "AI", "AG", "REMNE", "ED"].
        ufs: ex. ["TO", "GO"] (UF de origem).
        relatores: nome como aparece no portal, ex. ["NEY BELLO"].
        numero_processo: número CNJ, com ou sem pontuação.
        data_inicio / data_fim: DD/MM/AAAA ou AAAA-MM-DD.
        tipo_data: "julgamento" (padrão) ou "publicacao".
        ordenacao: "relevancia" (padrão), "recentes" ou "antigos".
        referencia_legislativa: norma indexada (índice manual, cobertura
            parcial — zero aqui NÃO prova ausência de precedentes).
        pagina / limite: paginação (limite 1–50, padrão 10). Mantenha o mesmo
            limite ao paginar.
        incluir_estatisticas: devolve as contagens por tribunal, órgão,
            classe, tipo e UF (útil para mapear a jurisprudência).
"""

DESC_BUSCA = """Busca TEXTUAL na Jurisprudência Unificada da Justiça Federal (CJF).

    Fonte oficial: jurisprudencia.cjf.jus.br (portal novo). Ementas, datas e
    relatores vêm do índice oficial e podem ser citados após ler_decisao.

    OPERADORES do portal (escreva-os em MAIÚSCULAS na query):
        termo1 termo2        → ESPAÇO equivale a E (ambos no documento) —
                               diferente do portal antigo, onde era expressão exata
        termo1 E termo2      → ambos no documento
        termo1 OU termo2     → qualquer um
        termo1 NÃO termo2    → exclui o segundo
        termo1 ADJ termo2    → adjacentes, na ordem (expressão exata);
                               "expressão entre aspas" tem o mesmo efeito
        termo1 PROX5 termo2  → até 5 palavras de distância
        termo1 COM termo2    → no mesmo campo de texto
        termo1 MESMO termo2  → no mesmo campo, incluindo o inteiro teor
    NÃO há truncamento por radical ($ ou *): "desapropria$" é lido como a
    palavra literal. Para variações, use OU (desapropriação OU desapropriado)
    ou a busca_semantica.
    Para descrever um caso em linguagem natural, prefira busca_semantica.
    {filtros}
    Returns:
        resultados (doc_id, tribunal, tipo, numero, classe, relator,
        orgao_julgador, data_julgamento, data_publicacao, ementa resumida),
        total_no_servidor (use este número para afirmar quantidades),
        total_exato, pagina, limite; campo `erro` em caso de falha.
""".format(filtros=_DOC_FILTROS)

DESC_SEMANTICA = """Busca SEMÂNTICA: descreva o caso com suas palavras e o portal encontra
    decisões de sentido próximo, mesmo sem as mesmas palavras.

    Ex.: "imóvel ocupado pelo DNIT para obra de rodovia sem indenização ao
    proprietário". Não use operadores aqui.

    LIMITE: o portal considera só os 150 documentos mais próximos; totais e
    estatísticas se referem a esse recorte, não ao acervo inteiro. Para
    contagens do acervo, use buscar_jurisprudencia.
    {filtros}
""".format(filtros=_DOC_FILTROS)


@mcp.tool(description=DESC_BUSCA)
async def buscar_jurisprudencia(
    query: str = "",
    tribunais: Optional[list[str]] = None,
    tipos: Optional[list[str]] = None,
    orgaos_julgadores: Optional[list[str]] = None,
    classes: Optional[list[str]] = None,
    ufs: Optional[list[str]] = None,
    relatores: Optional[list[str]] = None,
    numero_processo: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    tipo_data: str = "julgamento",
    ordenacao: str = "relevancia",
    referencia_legislativa: str = "",
    pagina: int = 1,
    limite: int = 10,
    incluir_estatisticas: bool = False,
) -> dict:
    limite = max(1, min(limite, 50))
    if not query.strip() and not any(
        [tribunais and tribunais != ["TRF1"], tipos, orgaos_julgadores, classes, ufs,
         relatores, numero_processo, data_inicio, data_fim, referencia_legislativa]
    ):
        return {"erro": "Informe uma query ou ao menos um filtro além do tribunal."}
    client = await _get_client()
    try:
        res = await client.pesquisar(
            query,
            tribunais=["TRF1"] if tribunais is None else tribunais,
            tipos=tipos,
            orgaos_julgadores=orgaos_julgadores,
            classes=classes,
            ufs=ufs,
            relatores=relatores,
            numero_processo=numero_processo,
            data_inicio=data_inicio,
            data_fim=data_fim,
            tipo_data=tipo_data,
            ordenacao=ordenacao,
            referencia_legislativa=referencia_legislativa,
            pagina=pagina,
            por_pagina=limite,
        )
    except Exception as e:  # noqa: BLE001 — devolvido ao modelo como erro
        return _erro(e)
    return _formatar(
        res, pagina=pagina, limite=limite, estatisticas=incluir_estatisticas,
        extra={"modo": "textual", "query_executada": query,
               "tribunais": ["TRF1"] if tribunais is None else tribunais},
    )


@mcp.tool(description=DESC_SEMANTICA)
async def busca_semantica(
    descricao: str,
    tribunais: Optional[list[str]] = None,
    tipos: Optional[list[str]] = None,
    orgaos_julgadores: Optional[list[str]] = None,
    classes: Optional[list[str]] = None,
    ufs: Optional[list[str]] = None,
    relatores: Optional[list[str]] = None,
    data_inicio: str = "",
    data_fim: str = "",
    tipo_data: str = "julgamento",
    ordenacao: str = "relevancia",
    pagina: int = 1,
    limite: int = 10,
    incluir_estatisticas: bool = False,
) -> dict:
    """Busca SEMÂNTICA: descreva o caso com suas palavras e o portal encontra
    decisões de sentido próximo, mesmo sem as mesmas palavras.

    Ex.: "imóvel ocupado pelo DNIT para obra de rodovia sem indenização ao
    proprietário". Não use operadores aqui.

    LIMITE: o portal considera só os 150 documentos mais próximos; totais e
    estatísticas se referem a esse recorte, não ao acervo inteiro. Para
    contagens do acervo, use buscar_jurisprudencia.
    """ + _DOC_FILTROS
    limite = max(1, min(limite, 50))
    client = await _get_client()
    try:
        res = await client.pesquisar_semantica(
            descricao,
            tribunais=["TRF1"] if tribunais is None else tribunais,
            tipos=tipos,
            orgaos_julgadores=orgaos_julgadores,
            classes=classes,
            ufs=ufs,
            relatores=relatores,
            data_inicio=data_inicio,
            data_fim=data_fim,
            tipo_data=tipo_data,
            ordenacao=ordenacao,
            pagina=pagina,
            por_pagina=limite,
        )
    except Exception as e:  # noqa: BLE001
        return _erro(e)
    return _formatar(
        res, pagina=pagina, limite=limite, estatisticas=incluir_estatisticas,
        extra={
            "modo": "semantica",
            "descricao": descricao,
            "tribunais": ["TRF1"] if tribunais is None else tribunais,
            "limite_semantico": res.limite_semantico or LIMITE_SEMANTICO,
        },
    )


@mcp.tool()
async def ler_decisao(
    numero_ou_doc_id: str,
    tribunal: str = "",
    incluir_inteiro_teor: bool = True,
) -> dict:
    """Lê uma decisão completa pelo número CNJ (com ou sem pontuação) ou pelo
    doc_id devolvido nas buscas.

    Use SEMPRE antes de citar uma decisão em peça. Devolve ementa e
    dispositivo integrais (sem o corte das listas), metadados, link do
    inteiro teor e citacao_abnt pronta. O texto do inteiro teor vem apenas
    quando o portal o disponibiliza (varia por tribunal e documento).

    Args:
        numero_ou_doc_id: ex. "1026464-33.2024.4.01.3300" ou o doc_id.
        tribunal: opcional, restringe a busca pelo número (ex. "TRF1").
        incluir_inteiro_teor: se False, não traz o texto do inteiro teor.
    """
    client = await _get_client()
    try:
        d = await client.ler_decisao(
            numero_ou_doc_id, tribunal=tribunal or None, incluir_inteiro_teor=incluir_inteiro_teor
        )
    except Exception as e:  # noqa: BLE001
        return _erro(e)
    out = d.completo()
    if incluir_inteiro_teor and d.inteiro_teor:
        out["inteiro_teor"] = d.inteiro_teor
    return out


@mcp.tool()
async def buscar_similares(doc_id: str, limite: int = 10) -> dict:
    """Precedentes semelhantes a uma decisão já encontrada (recurso
    "similares" do portal). Informe o doc_id devolvido pelas buscas."""
    client = await _get_client()
    try:
        docs = await client.similares(doc_id, limite=max(1, min(limite, 50)))
    except Exception as e:  # noqa: BLE001
        return _erro(e)
    return {
        "doc_id_origem": doc_id,
        "resultados": [d.resumo() for d in docs if d.doc_id != doc_id],
    }


@mcp.tool()
async def verificar_citacao(numero_ou_doc_id: str, trecho: str, tribunal: str = "") -> dict:
    """Confere se um trecho aparece LITERALMENTE na decisão publicada.

    ⚠️ Use SEMPRE antes de citar entre aspas. Se `valido` for False, não cite
    entre aspas — parafraseie ou confira o documento original. A comparação
    tolera acentos, maiúsculas e espaços, mas não troca ou omissão de
    palavras. Cobre ementa, dispositivo e, quando o portal o fornece, o
    inteiro teor.
    """
    client = await _get_client()
    try:
        return await client.verificar_citacao(numero_ou_doc_id, trecho, tribunal=tribunal or None)
    except Exception as e:  # noqa: BLE001
        return _erro(e)


@mcp.tool()
async def listar_tribunais() -> dict:
    """Códigos aceitos no filtro `tribunais` das buscas."""
    return {
        "tribunais": [{"codigo": k, "nome": v} for k, v in TRIBUNAIS.items()],
        "padrao": ["TRF1"],
        "todos": "passe tribunais=[] para pesquisar em todos",
    }


def main() -> None:
    """Entry point do `uv run jurisprudencia-cjf-mcp`."""
    mcp.run()


if __name__ == "__main__":
    main()
