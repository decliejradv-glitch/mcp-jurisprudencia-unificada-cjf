"""Cliente da API pública da Jurisprudência Unificada do CJF.

O portal novo (jurisprudencia.cjf.jus.br, app Angular) conversa com uma API
JSON sob /api. Ao contrário do portal antigo (JSF/PrimeFaces), não há
ViewState, handshake de formulário nem raspagem de HTML: cada consulta é uma
única requisição JSON. Endpoints públicos usados aqui (mapeados em dez/2026):

    POST /api/jurisprudencia/pesquisar            busca textual (operadores)
    POST /api/jurisprudencia/pesquisa-semantica   busca semântica (até 150)
    GET  /api/jurisprudencia/documento/{id}       documento completo
    GET  /api/jurisprudencia/documento/{id}/campo/{campo}
                                                  um campo sem truncamento
    GET  /api/jurisprudencia/similar/{id}         precedentes semelhantes

O Chat JurIA (/api/chat, /api/chat/stream, /api/chat/sessoes) exige login
institucional pelo SSO do CJF e é restrito a servidores da Justiça Federal,
do STJ e do STF; por isso NÃO é acessado por este cliente.

Transporte (variável de ambiente CJF_BACKEND):
- "httpx" (padrão): requisições diretas, sem navegador.
- "navegador": Chromium do Playwright, que abre o portal como um usuário
  comum e faz as chamadas de dentro da página. Útil se a camada de proteção
  do portal (F5/TSPD) passar a recusar requisições diretas. Não usa nenhum
  recurso para disfarçar a automação: se o portal bloquear, o bloqueio é
  respeitado e informado.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import sys
import time
from typing import Any
from urllib.parse import quote

import httpx

from jurisprudencia_cjf_mcp import __version__
from jurisprudencia_cjf_mcp.models import (
    ORDENACOES,
    TIPOS_DATA,
    TIPOS_DOCUMENTO,
    TRIBUNAIS,
    Decisao,
    Resultado,
    data_para_api,
    limpar_texto,
    normalizar,
    so_digitos,
)

BASE_URL = os.environ.get("CJF_BASE_URL", "https://jurisprudencia.cjf.jus.br").rstrip("/")
API = f"{BASE_URL}/api"
BACKEND = os.environ.get("CJF_BACKEND", "httpx").strip().lower()
HEADLESS = os.environ.get("CJF_HEADLESS", "1").strip() != "0"
# intervalo mínimo entre requisições (segundos) — uso responsável do portal
INTERVALO = float(os.environ.get("CJF_INTERVALO", "0.5"))
USER_AGENT = os.environ.get(
    "CJF_USER_AGENT",
    f"jurisprudencia-cjf-mcp/{__version__} (pesquisa juridica pontual; MCP)",
)

CAMPOS_LEITURA = ("ementa", "decisao", "inteiro_teor")
LIMITE_SEMANTICO = 150


class ConsultaFalhou(Exception):
    """O portal respondeu com erro ou com conteúdo inesperado."""


class ConsultaBloqueada(ConsultaFalhou):
    """O portal devolveu uma página (HTML) no lugar de JSON — provável bloqueio."""


def _cabecalhos_json() -> dict[str, str]:
    return {"Accept": "application/json", "Content-Type": "application/json"}


def _decodificar(status: int, tipo: str, texto: str, url: str) -> Any:
    if status >= 400:
        detalhe = texto[:200].strip()
        raise ConsultaFalhou(f"o portal respondeu HTTP {status} em {url}: {detalhe}")
    try:
        return json.loads(texto)
    except ValueError:
        if "html" in (tipo or "").lower() or texto.lstrip().startswith("<"):
            raise ConsultaBloqueada(
                "o portal devolveu uma página HTML em vez de dados JSON — "
                "provavelmente a camada de proteção do site recusou a requisição "
                "direta. Tente CJF_BACKEND=navegador ou aguarde alguns minutos"
            ) from None
        raise ConsultaFalhou(f"resposta não-JSON do portal em {url}") from None


# ------------------------------------------------------------------ transporte


class _TransporteHttpx:
    def __init__(self, timeout: float, transport: httpx.AsyncBaseTransport | None = None):
        self._http = httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"},
            timeout=timeout,
            follow_redirects=True,
            transport=transport,
        )

    async def get(self, url: str) -> Any:
        r = await self._http.get(url, headers={"Accept": "application/json"})
        return _decodificar(r.status_code, r.headers.get("content-type", ""), r.text, url)

    async def post(self, url: str, corpo: dict) -> Any:
        r = await self._http.post(
            url,
            content=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
            headers=_cabecalhos_json(),
        )
        return _decodificar(r.status_code, r.headers.get("content-type", ""), r.text, url)

    async def fechar(self) -> None:
        await self._http.aclose()


_JS_FETCH = """async ([url, metodo, corpo, cabecalhos]) => {
    const r = await fetch(url, {
        method: metodo,
        headers: cabecalhos,
        body: corpo === null ? undefined : corpo,
        credentials: 'same-origin',
    });
    return {status: r.status, tipo: r.headers.get('content-type') || '', texto: await r.text()};
}"""


class _TransporteNavegador:
    """Chromium do Playwright aberto no portal; as chamadas saem da própria página."""

    def __init__(self, timeout: float):
        self._timeout_ms = timeout * 1000
        self._pilha: contextlib.AsyncExitStack | None = None
        self._page: Any = None
        self._lock = asyncio.Lock()

    async def _pagina(self) -> Any:
        if self._page is not None and not self._page.is_closed():
            return self._page
        await self.fechar()
        try:
            from playwright.async_api import async_playwright  # import tardio
        except ImportError as e:
            raise ConsultaFalhou(
                "CJF_BACKEND=navegador exige o Playwright: rode "
                "`uv sync --extra navegador` e `uv run playwright install chromium`"
            ) from e
        pilha = contextlib.AsyncExitStack()
        # stdout é o canal do protocolo MCP: nada do navegador pode sair nele
        with contextlib.redirect_stdout(sys.stderr):
            pw = await pilha.enter_async_context(async_playwright())
            browser = await pw.chromium.launch(headless=HEADLESS)
            pilha.push_async_callback(browser.close)
        self._pilha = pilha
        self._page = await browser.new_page(locale="pt-BR")
        self._page.set_default_timeout(self._timeout_ms)
        resp = await self._page.goto(f"{BASE_URL}/", wait_until="networkidle")
        if resp is None or resp.status >= 400:
            raise ConsultaFalhou("o navegador não conseguiu abrir o portal")
        return self._page

    async def _chamar(self, url: str, metodo: str, corpo: dict | None) -> Any:
        async with self._lock:
            page = await self._pagina()
            cabecalhos = _cabecalhos_json() if corpo is not None else {"Accept": "application/json"}
            r = await page.evaluate(
                _JS_FETCH,
                [url, metodo, None if corpo is None else json.dumps(corpo, ensure_ascii=False), cabecalhos],
            )
        return _decodificar(r["status"], r["tipo"], r["texto"], url)

    async def get(self, url: str) -> Any:
        return await self._chamar(url, "GET", None)

    async def post(self, url: str, corpo: dict) -> Any:
        return await self._chamar(url, "POST", corpo)

    async def fechar(self) -> None:
        pilha, self._pilha, self._page = self._pilha, None, None
        if pilha is not None:
            with contextlib.suppress(Exception):
                await pilha.aclose()


# ------------------------------------------------------------------ cliente


def _lista(valor: str | list[str] | None) -> list[str]:
    if not valor:
        return []
    if isinstance(valor, str):
        valor = [valor]
    return [v.strip() for v in valor if v and v.strip()]


class CJFClient:
    def __init__(
        self,
        timeout: float = 40.0,
        *,
        backend: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        intervalo: float | None = None,
    ):
        backend = (backend or BACKEND).lower()
        if backend == "navegador":
            self._t: Any = _TransporteNavegador(timeout)
        elif backend == "httpx":
            self._t = _TransporteHttpx(timeout, transport)
        else:
            raise ValueError(f"CJF_BACKEND inválido: {backend!r}; use 'httpx' ou 'navegador'")
        self._intervalo = INTERVALO if intervalo is None else intervalo
        self._ultima = 0.0
        self._ritmo = asyncio.Lock()

    async def fechar(self) -> None:
        await self._t.fechar()

    async def _aguardar_vez(self) -> None:
        async with self._ritmo:
            espera = self._ultima + self._intervalo - time.monotonic()
            if espera > 0:
                await asyncio.sleep(espera)
            self._ultima = time.monotonic()

    async def _get(self, caminho: str) -> Any:
        await self._aguardar_vez()
        return await self._t.get(f"{API}{caminho}")

    async def _post(self, caminho: str, corpo: dict) -> Any:
        await self._aguardar_vez()
        return await self._t.post(f"{API}{caminho}", corpo)

    # -------------------------------------------------------------- busca

    @staticmethod
    def montar_corpo(
        query: str = "",
        *,
        tribunais: str | list[str] | None = None,
        tipos: str | list[str] | None = None,
        orgaos_julgadores: str | list[str] | None = None,
        classes: str | list[str] | None = None,
        ufs: str | list[str] | None = None,
        relatores: str | list[str] | None = None,
        relator_convocado: str = "",
        relatores_acordao: str | list[str] | None = None,
        numero_processo: str = "",
        data_inicio: str = "",
        data_fim: str = "",
        tipo_data: str = "julgamento",
        ordenacao: str = "relevancia",
        referencia_legislativa: str = "",
        pagina: int = 1,
        por_pagina: int = 10,
    ) -> dict:
        """Monta o corpo JSON exatamente como o front-end do portal envia."""
        filtros: dict[str, list[str]] = {}

        trib = [t.upper() for t in _lista(tribunais)]
        desconhecidos = set(trib) - set(TRIBUNAIS)
        if desconhecidos:
            raise ValueError(
                f"tribunais desconhecidos: {sorted(desconhecidos)}; use {sorted(TRIBUNAIS)}"
            )
        if trib:
            filtros["TRIBUNAL"] = trib

        tipos_api = []
        for t in _lista(tipos):
            chave = normalizar(t).upper().replace(" ", "_")
            if chave not in TIPOS_DOCUMENTO:
                raise ValueError(f"tipo inválido: {t!r}; use {sorted(TIPOS_DOCUMENTO)}")
            tipos_api.append(TIPOS_DOCUMENTO[chave])
        if tipos_api:
            filtros["TIPO_DOCUMENTO"] = tipos_api
        if _lista(orgaos_julgadores):
            filtros["ORGAO_JULGADOR"] = [o.upper() for o in _lista(orgaos_julgadores)]
        if _lista(classes):
            filtros["CLASSE"] = [c.upper() for c in _lista(classes)]
        if _lista(ufs):
            filtros["UF"] = [u.upper() for u in _lista(ufs)]

        if tipo_data not in TIPOS_DATA:
            raise ValueError(f"tipo_data inválido: {tipo_data!r}; use {sorted(TIPOS_DATA)}")
        if ordenacao not in ORDENACOES:
            raise ValueError(f"ordenacao inválida: {ordenacao!r}; use {sorted(ORDENACOES)}")
        if not 1 <= por_pagina <= 50:
            raise ValueError("por_pagina deve ficar entre 1 e 50")
        if pagina < 1:
            raise ValueError("pagina deve ser 1 ou maior")

        return {
            "query": query or "",
            "filters": filtros,
            "sort": ORDENACOES[ordenacao],
            "page_size": por_pagina,
            "current_page": pagina,
            "process_number": numero_processo.strip() or None,
            "decision_date_start": data_para_api(data_inicio, "data_inicio") if data_inicio else None,
            "decision_date_end": data_para_api(data_fim, "data_fim") if data_fim else None,
            "date_type": TIPOS_DATA[tipo_data],
            "rapporteurs": [r.upper() for r in _lista(relatores)],
            "revisors": [],
            "relator_convocado": relator_convocado.strip().upper(),
            "relator_acordaos": [r.upper() for r in _lista(relatores_acordao)],
            "ref_legislativa": referencia_legislativa.strip(),
        }

    async def pesquisar(self, query: str = "", **kwargs: Any) -> Resultado:
        """Busca textual, com os operadores do portal (E, OU, NÃO, ADJ, PROXn, COM, MESMO)."""
        corpo = self.montar_corpo(query, **kwargs)
        return Resultado.da_resposta(await self._post("/jurisprudencia/pesquisar", corpo))

    async def pesquisar_semantica(self, descricao: str, **kwargs: Any) -> Resultado:
        """Busca semântica: descreva o caso em linguagem natural. O portal só
        considera os 150 documentos mais próximos."""
        if not descricao.strip():
            raise ValueError("a busca semântica precisa de uma descrição do caso")
        corpo = self.montar_corpo(descricao, **kwargs)
        return Resultado.da_resposta(await self._post("/jurisprudencia/pesquisa-semantica", corpo))

    # -------------------------------------------------------------- leitura

    async def documento(self, doc_id: str) -> Decisao:
        if not doc_id.strip():
            raise ValueError("informe o doc_id")
        res = Resultado.da_resposta(await self._get(f"/jurisprudencia/documento/{quote(doc_id, safe='')}"))
        if not res.decisoes:
            raise ConsultaFalhou(f"documento {doc_id!r} não encontrado")
        return res.decisoes[0]

    async def campo(self, doc_id: str, campo: str) -> str:
        """Lê um campo inteiro (sem o corte das listas de resultado)."""
        campo = campo.lower()
        if campo not in CAMPOS_LEITURA:
            raise ValueError(f"campo inválido: {campo!r}; use {CAMPOS_LEITURA}")
        r = await self._get(f"/jurisprudencia/documento/{quote(doc_id, safe='')}/campo/{campo}")
        return limpar_texto((r or {}).get("texto"))

    async def ler_decisao(
        self,
        numero_ou_id: str,
        tribunal: str | None = None,
        incluir_inteiro_teor: bool = True,
    ) -> Decisao:
        """Localiza pelo número CNJ (com ou sem pontuação) ou pelo doc_id e
        completa ementa, dispositivo e inteiro teor com os campos sem corte."""
        alvo = numero_ou_id.strip()
        digitos = so_digitos(alvo)
        # número de processo: só dígitos e pontuação; doc_id: hash hexadecimal
        eh_numero = bool(re.fullmatch(r"[\d.\-/\s]+", alvo))
        if eh_numero and len(digitos) < 7:
            raise ValueError(f"número muito curto para localizar com segurança: {numero_ou_id!r}")
        if eh_numero:
            res = await self.pesquisar(
                "",
                numero_processo=alvo,
                tribunais=[tribunal] if tribunal else None,
                por_pagina=20,
            )
            candidatos = [d for d in res.decisoes if so_digitos(d.numero) == digitos] or res.decisoes
            if not candidatos:
                raise ConsultaFalhou(f"nenhum documento encontrado para o processo {numero_ou_id!r}")
            d = candidatos[0]
            outros = [c.doc_id for c in candidatos[1:]]
        else:
            d = await self.documento(alvo)
            outros = []

        # as listas podem cortar o dispositivo (DECISAO_TRUNCADA); os campos
        # individuais vêm inteiros
        campos = ["ementa", "decisao"] + (["inteiro_teor"] if incluir_inteiro_teor else [])
        for campo in campos:
            with contextlib.suppress(ConsultaFalhou):
                texto = await self.campo(d.doc_id, campo)
                if texto:
                    setattr(d, campo, texto)
        d.decisao_truncada = False
        if outros:
            d.observacoes = (
                (d.observacoes + "\n") if d.observacoes else ""
            ) + f"Outros documentos do mesmo processo (doc_id): {', '.join(outros)}"
        return d

    async def similares(self, doc_id: str, limite: int = 10) -> list[Decisao]:
        r = await self._get(f"/jurisprudencia/similar/{quote(doc_id, safe='')}")
        return Resultado.da_resposta(r).decisoes[: max(1, limite)]

    async def verificar_citacao(
        self, numero_ou_id: str, trecho: str, tribunal: str | None = None
    ) -> dict:
        """Confere se o trecho aparece literalmente na ementa, no dispositivo ou
        (quando o portal o fornece) no inteiro teor."""
        if not normalizar(trecho):
            raise ValueError("informe o trecho a verificar")
        d = await self.ler_decisao(numero_ou_id, tribunal=tribunal)
        alvo = normalizar(trecho)
        achado = None
        for nome, texto in (("ementa", d.ementa), ("dispositivo", d.decisao), ("inteiro_teor", d.inteiro_teor)):
            if texto and alvo in normalizar(texto):
                achado = nome
                break
        if achado:
            motivo = f"trecho encontrado literalmente no campo '{achado}' publicado no portal do CJF"
        else:
            cobertura = "ementa, dispositivo e inteiro teor" if d.inteiro_teor else "ementa e dispositivo (o portal não forneceu o inteiro teor deste documento)"
            motivo = (
                f"trecho NÃO encontrado em {cobertura}. Não cite entre aspas sem "
                "conferir no documento original (url_inteiro_teor)."
            )
        return {
            "valido": bool(achado),
            "campo": achado,
            "motivo": motivo,
            "numero": d.numero,
            "tribunal": d.tribunal,
            "doc_id": d.doc_id,
            "url_inteiro_teor": d.url_inteiro_teor or None,
            "citacao_abnt": d.citacao_abnt(),
        }
