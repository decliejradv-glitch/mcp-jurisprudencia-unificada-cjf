"""Servidor MCP da Jurisprudência Unificada do CJF (jurisprudencia.cjf.jus.br).

Ferramentas (sufixo _cjf, padrão comum v1):
- buscar_jurisprudencia_cjf: busca textual com operadores e filtros
- busca_semantica_cjf: descreva o caso em linguagem natural
- ler_decisao_cjf: documento completo pelo número CNJ ou id
- buscar_similares_cjf: precedentes semelhantes a um documento
- verificar_citacao_cjf: confere um trecho antes de citá-lo entre aspas
- listar_tribunais_cjf: códigos aceitos no filtro de tribunal
"""
from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from typing import Literal, Optional

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field
from typing_extensions import Annotated

from jurisprudencia_cjf_mcp import __version__, formatacao as fmt
from jurisprudencia_cjf_mcp.client import (
    CJFClient,
    ConsultaBloqueada,
    ConsultaFalhou,
    LimiteAtingido,
    PrazoEsgotado,
)
from jurisprudencia_cjf_mcp.models import TRIBUNAIS
from jurisprudencia_cjf_mcp.resumir import TAMANHO_MAXIMO, TAMANHO_MINIMO, TAMANHO_PADRAO

_client: Optional[CJFClient] = None
_client_lock = asyncio.Lock()


@asynccontextmanager
async def _ciclo_de_vida(_server: FastMCP):
    try:
        yield
    finally:
        if _client is not None:
            await _client.fechar()


mcp = FastMCP("jurisprudencia-cjf", instructions=fmt.INSTRUCOES, lifespan=_ciclo_de_vida)
mcp._mcp_server.version = __version__

ANOTACOES = ToolAnnotations(readOnlyHint=True, openWorldHint=True, idempotentHint=True)


async def _get_client() -> CJFClient:
    global _client
    async with _client_lock:
        if _client is None:
            _client = CJFClient()
        return _client


def _texto(texto: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=texto)])


def _erro(e: Exception) -> CallToolResult:
    if isinstance(e, ValueError):
        msg = f"Parâmetro inválido: {e}. Corrija o pedido e tente de novo."
    elif isinstance(e, ConsultaBloqueada):
        msg = (
            f"Consulta não feita: {e}. Até lá, responda só com os resultados que já vieram, sem inventar nada; "
            f"a busca manual em {fmt.URL_PORTAL} pode continuar funcionando no navegador."
        )
    elif isinstance(e, LimiteAtingido):
        msg = f"Consulta não feita: {e}. Enquanto isso, use apenas os resultados que já vieram, sem inventar nada."
    elif isinstance(e, PrazoEsgotado):
        msg = (
            f"Consulta interrompida: {e}. O portal pode estar lento; tente de novo em alguns minutos, "
            "e enquanto isso não invente resultados."
        )
    elif isinstance(e, ConsultaFalhou):
        msg = f"Falha ao consultar a {fmt.NOME_PORTAL}: {e}. Tente de novo em alguns minutos; não invente resultados."
    else:
        msg = f"Erro inesperado no conector ({type(e).__name__}: {e}). Não invente resultados; avise a pessoa."
    return CallToolResult(content=[TextContent(type="text", text=msg)], isError=True)


def _tribunais(valor: Optional[list[str]]) -> Optional[list[str]]:
    """None = padrão (TRF1); [] ou ["todos"] = todos os tribunais."""
    if valor is None:
        return None
    lista = [v.strip() for v in valor if v and v.strip()]
    if any(v.lower() in ("todos", "todos os tribunais", "*") for v in lista):
        return []
    return lista


def _tipo(valor: Optional[str | list[str]]) -> list[str]:
    if not valor:
        return []
    lista = [valor] if isinstance(valor, str) else list(valor)
    return [v for v in lista if v and v.strip().lower() != "todos"]


# ------------------------------------------------------------------ descrições

DESC_FILTROS = """
Filtros (todos opcionais; use só quando a pessoa pedir esse recorte):
- tribunais: códigos "TRF1" (padrão do conector), "TRF2"…"TRF6", "STJ", "STF", "TNU", "JEF1", "CJF". [] ou ["todos"] = todos os tribunais.
- tipo: "acordaos", "decisoes_monocraticas" e/ou "sumulas" (padrão: todos os tipos).
- orgaos_julgadores (ex.: ["TERCEIRA TURMA"]), classes (siglas, ex.: ["AC", "AI"]), ufs (UF de origem, ex.: ["TO"]).
- magistrados: relator(a), nome exato como no portal (ex.: ["NEY BELLO"]).
- data_inicio / data_fim: DD/MM/AAAA (também DD-MM-AAAA ou AAAA-MM-DD). tipo_data: "julgamento" (padrão) ou "publicacao".
- ordenacao: "relevancia" (padrão), "recentes" ou "antigos".
- pagina / resultados_por_pagina (1 a 50, padrão 10). contagens=true traz os totais por tribunal, tipo, órgão etc.
- modo "resumo": só cabeçalho e parte final de cada ementa, para varrer muitos resultados; tamanho_maximo_ementa (100 a 8000, padrão 4000).
"""

DESC_BUSCA = (
    "Busca TEXTUAL na Jurisprudência Unificada do CJF (jurisprudencia.cjf.jus.br), base oficial com TRF1 a TRF6, "
    "STJ, STF, TNU e Turmas Recursais. Por padrão consulta só o TRF1 (aparece na linha de filtros). "
    "Devolve, para cada julgado: processo, tribunal, classe, tipo, relator(a), órgão julgador, UF, datas, a citação "
    "oficial no formato do botão \"Copiar citação\" do portal, a ementa e o id.\n"
    "Sintaxe (operadores em MAIÚSCULAS): espaço = E; OU = alternativas; NÃO = exclui; ADJ ou \"aspas\" = expressão "
    "exata; PROX5 = até 5 palavras de distância; COM = mesmo campo; MESMO = mesmo campo, inclusive inteiro teor. "
    "Não há truncamento por radical ($ ou *). Pesquise com as palavras da pessoa. Para descrever um caso em "
    "linguagem natural, use busca_semantica_cjf.\n" + DESC_FILTROS
    + "- numero_processo: número CNJ, com ou sem pontuação.\n"
    "- referencia_legislativa: norma indexada (índice manual, cobertura parcial: zero aqui NÃO prova ausência de precedentes)."
)

DESC_SEMANTICA = (
    "Busca SEMÂNTICA na Jurisprudência Unificada do CJF: descreva o caso com as palavras da pessoa e o portal acha "
    "decisões de sentido próximo, mesmo sem as mesmas palavras. Ex.: \"imóvel ocupado pelo DNIT para obra de "
    "rodovia sem indenização ao proprietário\". Não use operadores.\n"
    "LIMITE: o portal só considera os 150 documentos mais próximos; totais e contagens se referem a esse recorte, "
    "não ao acervo inteiro. Por padrão consulta só o TRF1.\n" + DESC_FILTROS
)

# ------------------------------------------------------------------ tipos dos parâmetros

Termo = Annotated[str, Field(description='Palavras ou expressão, com os operadores do portal. Ex.: desapropriação ADJ indireta')]
Tribunais = Annotated[Optional[list[str]], Field(description='Códigos dos tribunais. Omitido = TRF1 (padrão). [] ou ["todos"] = todos.')]
Tipo = Annotated[
    Optional[list[Literal["acordaos", "decisoes_monocraticas", "sumulas", "todos"]]],
    Field(description="Tipos de documento. Omitido = todos os tipos."),
]
Lista = Optional[list[str]]
Data = Annotated[str, Field(description="DD/MM/AAAA (também DD-MM-AAAA ou AAAA-MM-DD).")]
Ordenacao = Literal["relevancia", "recentes", "antigos"]
TipoData = Literal["julgamento", "publicacao"]
Pagina = Annotated[int, Field(ge=1, description="Página de resultados (começa em 1).")]
PorPagina = Annotated[int, Field(ge=1, le=50, description="Julgados por página (1 a 50). Mantenha o mesmo valor ao paginar.")]
Modo = Annotated[Literal["completo", "resumo"], Field(description='"completo": ementa até tamanho_maximo_ementa. "resumo": cabeçalho e parte final.')]
TamEmenta = Annotated[int, Field(ge=TAMANHO_MINIMO, le=TAMANHO_MAXIMO, description="Tamanho máximo de cada ementa (100 a 8000).")]


@mcp.tool(
    name="buscar_jurisprudencia_cjf",
    title="Buscar jurisprudência na base unificada do CJF",
    description=DESC_BUSCA,
    annotations=ANOTACOES,
)
async def buscar_jurisprudencia_cjf(
    termo: Termo = "",
    tribunais: Tribunais = None,
    tipo: Tipo = None,
    orgaos_julgadores: Lista = None,
    classes: Lista = None,
    ufs: Lista = None,
    magistrados: Lista = None,
    numero_processo: str = "",
    data_inicio: Data = "",
    data_fim: Data = "",
    tipo_data: TipoData = "julgamento",
    ordenacao: Ordenacao = "relevancia",
    referencia_legislativa: str = "",
    pagina: Pagina = 1,
    resultados_por_pagina: PorPagina = 10,
    contagens: bool = False,
    modo: Modo = "completo",
    tamanho_maximo_ementa: TamEmenta = TAMANHO_PADRAO,
) -> CallToolResult:
    trib = _tribunais(tribunais)
    tipos = _tipo(tipo)
    if not termo.strip() and not any(
        [trib, tipos, orgaos_julgadores, classes, ufs, magistrados, numero_processo.strip(),
         data_inicio.strip(), data_fim.strip(), referencia_legislativa.strip()]
    ):
        return _erro(ValueError("informe um termo de busca ou ao menos um filtro além do tribunal padrão"))
    filtros = fmt.Filtros(
        termo=termo, tribunais=trib, tipo=tipos, orgaos_julgadores=orgaos_julgadores or [],
        classes=classes or [], ufs=ufs or [], magistrados=magistrados or [], numero_processo=numero_processo,
        data_inicio=data_inicio, data_fim=data_fim, tipo_data=tipo_data,
        referencia_legislativa=referencia_legislativa, ordenacao=ordenacao,
    )
    client = await _get_client()
    try:
        with client.prazo():
            res = await client.pesquisar(
                termo,
                tribunais=[fmt.TRIBUNAL_PADRAO] if trib is None else trib,
                tipos=tipos, orgaos_julgadores=orgaos_julgadores, classes=classes, ufs=ufs,
                magistrados=magistrados, numero_processo=numero_processo, data_inicio=data_inicio,
                data_fim=data_fim, tipo_data=tipo_data, ordenacao=ordenacao,
                referencia_legislativa=referencia_legislativa, pagina=pagina, por_pagina=resultados_por_pagina,
            )
        texto = fmt.busca(
            res, filtros, pagina=pagina, por_pagina=resultados_por_pagina, modo=modo,
            tamanho_maximo_ementa=tamanho_maximo_ementa, com_contagens=contagens,
        )
    except Exception as e:  # noqa: BLE001 — devolvido ao modelo como erro
        return _erro(e)
    return _texto(texto)


@mcp.tool(
    name="busca_semantica_cjf",
    title="Busca semântica na base unificada do CJF",
    description=DESC_SEMANTICA,
    annotations=ANOTACOES,
)
async def busca_semantica_cjf(
    descricao: Annotated[str, Field(description="O caso descrito em linguagem natural, com as palavras da pessoa.")],
    tribunais: Tribunais = None,
    tipo: Tipo = None,
    orgaos_julgadores: Lista = None,
    classes: Lista = None,
    ufs: Lista = None,
    magistrados: Lista = None,
    data_inicio: Data = "",
    data_fim: Data = "",
    tipo_data: TipoData = "julgamento",
    ordenacao: Ordenacao = "relevancia",
    pagina: Pagina = 1,
    resultados_por_pagina: PorPagina = 10,
    contagens: bool = False,
    modo: Modo = "completo",
    tamanho_maximo_ementa: TamEmenta = TAMANHO_PADRAO,
) -> CallToolResult:
    trib = _tribunais(tribunais)
    tipos = _tipo(tipo)
    filtros = fmt.Filtros(
        termo=descricao, semantica=True, tribunais=trib, tipo=tipos, orgaos_julgadores=orgaos_julgadores or [],
        classes=classes or [], ufs=ufs or [], magistrados=magistrados or [], data_inicio=data_inicio,
        data_fim=data_fim, tipo_data=tipo_data, ordenacao=ordenacao,
    )
    client = await _get_client()
    try:
        with client.prazo():
            res = await client.pesquisar_semantica(
                descricao,
                tribunais=[fmt.TRIBUNAL_PADRAO] if trib is None else trib,
                tipos=tipos, orgaos_julgadores=orgaos_julgadores, classes=classes, ufs=ufs,
                magistrados=magistrados, data_inicio=data_inicio, data_fim=data_fim, tipo_data=tipo_data,
                ordenacao=ordenacao, pagina=pagina, por_pagina=resultados_por_pagina,
            )
        texto = fmt.busca(
            res, filtros, pagina=pagina, por_pagina=resultados_por_pagina, modo=modo,
            tamanho_maximo_ementa=tamanho_maximo_ementa, com_contagens=contagens,
        )
    except Exception as e:  # noqa: BLE001
        return _erro(e)
    return _texto(texto)


@mcp.tool(
    name="ler_decisao_cjf",
    title="Ler decisão completa (CJF)",
    description=(
        "Lê uma decisão da Jurisprudência Unificada do CJF pelo número CNJ (com ou sem pontuação) ou pelo id "
        "devolvido nas buscas. Devolve ementa e dispositivo inteiros (sem o corte das listas), metadados, a citação "
        "oficial no formato do botão \"Copiar citação\" do portal, o link do inteiro teor e, quando o portal o "
        "fornece, o texto do inteiro teor em partes (use a_partir_de para continuar)."
    ),
    annotations=ANOTACOES,
)
async def ler_decisao_cjf(
    id_ou_numero: Annotated[str, Field(description='Número CNJ (ex.: "1026464-33.2024.4.01.3300") ou o id da busca.')],
    tribunal: Annotated[str, Field(description='Opcional: restringe a busca pelo número (ex.: "TRF1").')] = "",
    incluir_inteiro_teor: bool = True,
    a_partir_de: Annotated[int, Field(ge=0, description="Posição (em caracteres) do inteiro teor a partir da qual ler.")] = 0,
    tamanho: Annotated[int, Field(ge=1000, le=100000, description="Quantos caracteres do inteiro teor devolver.")] = 30000,
) -> CallToolResult:
    client = await _get_client()
    try:
        with client.prazo():
            d = await client.ler_decisao(id_ou_numero, tribunal=tribunal or None, incluir_inteiro_teor=incluir_inteiro_teor)
        texto = fmt.decisao_completa(d, a_partir_de=a_partir_de, tamanho=tamanho, incluir_inteiro_teor=incluir_inteiro_teor)
    except Exception as e:  # noqa: BLE001
        return _erro(e)
    return _texto(texto)


@mcp.tool(
    name="buscar_similares_cjf",
    title="Buscar julgados similares (CJF)",
    description=(
        "Julgados semelhantes a uma decisão já encontrada (recurso \"similares\" do portal da Jurisprudência "
        "Unificada do CJF). Informe o id devolvido pelas buscas."
    ),
    annotations=ANOTACOES,
)
async def buscar_similares_cjf(
    id: Annotated[str, Field(description="O id do julgado, como aparece no resultado da busca.")],
    resultados_por_pagina: PorPagina = 10,
    modo: Modo = "completo",
    tamanho_maximo_ementa: TamEmenta = TAMANHO_PADRAO,
) -> CallToolResult:
    client = await _get_client()
    try:
        t0 = time.monotonic()
        antes = client.requisicoes
        with client.prazo():
            docs = await client.similares(id.strip(), limite=resultados_por_pagina)
        tempo = None if client.requisicoes == antes else time.monotonic() - t0
        texto = fmt.similares(docs, id.strip(), modo=modo, tamanho_maximo_ementa=tamanho_maximo_ementa, tempo_s=tempo)
    except Exception as e:  # noqa: BLE001
        return _erro(e)
    return _texto(texto)


@mcp.tool(
    name="verificar_citacao_cjf",
    title="Verificar citação (CJF)",
    description=(
        "Confere se um trecho aparece LITERALMENTE na decisão publicada, antes de citá-lo entre aspas numa peça. "
        "Procura na ementa, depois no dispositivo, depois no inteiro teor (quando o portal o fornece) e para no "
        "primeiro achado. Tolera acentos, maiúsculas e espaços, mas não troca ou omissão de palavras. "
        "Se 'Válido' for não, não cite entre aspas."
    ),
    annotations=ANOTACOES,
)
async def verificar_citacao_cjf(
    id_ou_numero: Annotated[str, Field(description="Número CNJ ou id do julgado.")],
    trecho: Annotated[str, Field(description="O trecho exato que se pretende citar entre aspas.")],
    tribunal: str = "",
) -> CallToolResult:
    client = await _get_client()
    try:
        with client.prazo():
            r = await client.verificar_citacao(id_ou_numero, trecho, tribunal=tribunal or None)
        texto = fmt.verificacao(r)
    except Exception as e:  # noqa: BLE001
        return _erro(e)
    return _texto(texto)


@mcp.tool(
    name="listar_tribunais_cjf",
    title="Listar tribunais (CJF)",
    description="Códigos aceitos no filtro `tribunais` das buscas na Jurisprudência Unificada do CJF.",
    annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True, idempotentHint=True),
)
async def listar_tribunais_cjf() -> CallToolResult:
    linhas = [f"- **{k}**: {v}" for k, v in TRIBUNAIS.items()]
    return _texto(
        "Códigos aceitos no filtro `tribunais`:\n"
        + "\n".join(linhas)
        + f"\n\nPadrão do conector: {fmt.TRIBUNAL_PADRAO}. Para pesquisar em todos, passe tribunais=[] ou [\"todos\"]."
    )


def main() -> None:
    """Entry point do `uv run jurisprudencia-cjf-mcp`."""
    mcp.run()


if __name__ == "__main__":
    main()
