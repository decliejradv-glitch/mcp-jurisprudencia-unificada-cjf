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

Respeito ao portal (padrão comum v1, item 8):
- fila única: uma requisição por vez, com intervalo mínimo e variação aleatória;
- cache em memória de 10 minutos (até 200 itens) para buscas, documentos e campos;
- orçamento de consultas por janela de tempo; ao estourar, responde na hora;
- disjuntor: diante de 403, 429 ou página HTML no lugar dos dados, para de
  consultar por um período e informa o horário de retorno (Brasília);
- limite por requisição e prazo total por chamada de ferramenta (< 60 s).
Nenhum recurso tenta contornar a proteção do portal.

Transporte (variável de ambiente CJF_BACKEND):
- "httpx" (padrão): requisições diretas, sem navegador.
- "navegador": Chromium do Playwright, que abre o portal como um usuário
  comum e faz as chamadas de dentro da página. Não usa nenhum recurso para
  disfarçar a automação: se o portal bloquear, o bloqueio é respeitado.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import json
import os
import random
import re
import sys
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from jurisprudencia_cjf_mcp import __version__
from jurisprudencia_cjf_mcp.models import (
    FUSO,
    ORDENACOES,
    TIPOS_DATA,
    TIPOS_DOCUMENTO,
    TRIBUNAIS,
    Decisao,
    Resultado,
    limpar_texto,
    normalizar,
    periodo,
    so_digitos,
)

BASE_URL = os.environ.get("CJF_BASE_URL", "https://jurisprudencia.cjf.jus.br").rstrip("/")
API = f"{BASE_URL}/api"
BACKEND = os.environ.get("CJF_BACKEND", "httpx").strip().lower()
HEADLESS = os.environ.get("CJF_HEADLESS", "1").strip() != "0"
USER_AGENT = os.environ.get(
    "CJF_USER_AGENT",
    f"jurisprudencia-cjf-mcp/{__version__} (pesquisa juridica pontual; MCP)",
)

CAMPOS_LEITURA = ("ementa", "decisao", "inteiro_teor")
NOMES_CAMPOS = {"ementa": "ementa", "decisao": "dispositivo", "inteiro_teor": "inteiro teor"}
LIMITE_SEMANTICO = 150


# ------------------------------------------------------------------ configuração


def _env_num(nome: str, padrao: float) -> float:
    valor = os.environ.get(nome, "").strip()
    if not valor:
        return padrao
    try:
        return float(valor.replace(",", "."))
    except ValueError:
        print(f"[jurisprudencia-cjf] {nome}={valor!r} inválido; usando {padrao}", file=sys.stderr)
        return padrao


@dataclass
class Config:
    """Parâmetros de ritmo e prazos. Padrões calibrados no portal real (ver
    docs/ENGENHARIA_REVERSA.md); todos ajustáveis por variável de ambiente."""

    intervalo_s: float = 1.0          # CJF_INTERVALO: pausa mínima entre requisições
    variacao_s: float = 0.5           # CJF_VARIACAO: acréscimo aleatório à pausa
    orcamento: int = 30               # CJF_ORCAMENTO: requisições por janela
    janela_s: float = 120.0           # CJF_JANELA_S: tamanho da janela do orçamento
    pausa_bloqueio_min: float = 10.0  # CJF_PAUSA_BLOQUEIO_MIN: pausa do disjuntor
    timeout_s: float = 20.0           # CJF_TIMEOUT_S: limite por requisição
    prazo_total_s: float = 45.0       # CJF_PRAZO_TOTAL_S: limite por chamada de ferramenta
    validade_cache_s: float = 600.0
    itens_cache: int = 200

    @classmethod
    def do_ambiente(cls) -> "Config":
        c = cls()
        return cls(
            intervalo_s=max(0.0, _env_num("CJF_INTERVALO", c.intervalo_s)),
            variacao_s=max(0.0, _env_num("CJF_VARIACAO", c.variacao_s)),
            orcamento=max(1, int(_env_num("CJF_ORCAMENTO", c.orcamento))),
            janela_s=max(1.0, _env_num("CJF_JANELA_S", c.janela_s)),
            pausa_bloqueio_min=max(0.0, _env_num("CJF_PAUSA_BLOQUEIO_MIN", c.pausa_bloqueio_min)),
            timeout_s=max(1.0, _env_num("CJF_TIMEOUT_S", c.timeout_s)),
            prazo_total_s=max(5.0, min(_env_num("CJF_PRAZO_TOTAL_S", c.prazo_total_s), 55.0)),
        )


# ------------------------------------------------------------------ erros


class ConsultaFalhou(Exception):
    """O portal respondeu com erro ou com conteúdo inesperado."""


class ConsultaBloqueada(ConsultaFalhou):
    """O portal recusou o acesso (403, 429 ou página HTML no lugar de JSON)."""


class LimiteAtingido(ConsultaFalhou):
    """O orçamento de consultas do conector se esgotou na janela atual."""


class PrazoEsgotado(ConsultaFalhou):
    """O prazo total da chamada de ferramenta acabou."""


def _hora_brasilia(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, FUSO).strftime("%H:%M")


def _cabecalhos_json() -> dict[str, str]:
    return {"Accept": "application/json", "Content-Type": "application/json"}


def _decodificar(status: int, tipo: str, texto: str, url: str) -> Any:
    if status in (403, 429):
        raise ConsultaBloqueada(f"o portal respondeu HTTP {status} (acesso recusado ou excesso de consultas)")
    if status >= 400:
        detalhe = texto[:200].strip()
        raise ConsultaFalhou(f"o portal respondeu HTTP {status} em {url}: {detalhe}")
    try:
        return json.loads(texto)
    except ValueError:
        if "html" in (tipo or "").lower() or texto.lstrip().startswith("<"):
            raise ConsultaBloqueada(
                "o portal devolveu uma página HTML em vez de dados JSON (provável recusa "
                "da camada de proteção do site)"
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

    async def get(self, url: str, timeout: float) -> Any:
        r = await self._http.get(url, headers={"Accept": "application/json"}, timeout=timeout)
        return _decodificar(r.status_code, r.headers.get("content-type", ""), r.text, url)

    async def post(self, url: str, corpo: dict, timeout: float) -> Any:
        r = await self._http.post(
            url,
            content=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
            headers=_cabecalhos_json(),
            timeout=timeout,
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

    async def get(self, url: str, timeout: float) -> Any:
        return await self._chamar(url, "GET", None)

    async def post(self, url: str, corpo: dict, timeout: float) -> Any:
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


# fim do prazo da chamada de ferramenta em curso (time.monotonic); None = sem prazo
_prazo_fim: contextvars.ContextVar[float | None] = contextvars.ContextVar("prazo_fim", default=None)


class CJFClient:
    def __init__(
        self,
        timeout: float | None = None,
        *,
        backend: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        intervalo: float | None = None,
        config: Config | None = None,
    ):
        self.config = config or Config.do_ambiente()
        if timeout is not None:
            self.config.timeout_s = timeout
        if intervalo is not None:
            self.config.intervalo_s = intervalo
            if intervalo == 0:
                self.config.variacao_s = 0
        backend = (backend or BACKEND).lower()
        if backend == "navegador":
            self._t: Any = _TransporteNavegador(self.config.timeout_s)
        elif backend == "httpx":
            self._t = _TransporteHttpx(self.config.timeout_s, transport)
        else:
            raise ValueError(f"CJF_BACKEND inválido: {backend!r}; use 'httpx' ou 'navegador'")
        self._ultima = 0.0
        self._fila = asyncio.Lock()
        self._recentes: deque[float] = deque()
        self._bloqueado_ate = 0.0  # epoch (time.time)
        self._cache: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self.requisicoes = 0  # contador de requisições efetivas ao portal

    async def fechar(self) -> None:
        await self._t.fechar()

    # -------------------------------------------------------------- prazo

    @contextlib.contextmanager
    def prazo(self, segundos: float | None = None):
        """Define o prazo total de uma chamada de ferramenta."""
        token = _prazo_fim.set(time.monotonic() + (segundos or self.config.prazo_total_s))
        try:
            yield
        finally:
            _prazo_fim.reset(token)

    @staticmethod
    def restante() -> float | None:
        fim = _prazo_fim.get()
        return None if fim is None else fim - time.monotonic()

    def _erro_prazo(self) -> PrazoEsgotado:
        return PrazoEsgotado(
            f"o prazo de {self.config.prazo_total_s:.0f} s desta consulta acabou antes da resposta do portal"
        )

    # -------------------------------------------------------------- disjuntor e orçamento

    def bloqueado_ate(self) -> str | None:
        """Se o disjuntor estiver aberto, devolve a hora (HH:MM, Brasília) de retorno."""
        if time.time() >= self._bloqueado_ate:
            return None
        return _hora_brasilia(self._bloqueado_ate)

    def _erro_bloqueio(self, motivo: str = "") -> ConsultaBloqueada:
        return ConsultaBloqueada(
            "o portal do CJF recusou as consultas automáticas"
            + (f" ({motivo})" if motivo else "")
            + f". Para não prolongar a recusa, o conector não vai consultar o portal até as "
            f"{self.bloqueado_ate()} (horário de Brasília)"
        )

    def _checar_orcamento(self) -> None:
        agora = time.monotonic()
        janela = self.config.janela_s
        while self._recentes and agora - self._recentes[0] >= janela:
            self._recentes.popleft()
        if len(self._recentes) >= self.config.orcamento:
            espera = int(self._recentes[0] + janela - agora) + 1
            raise LimiteAtingido(
                f"o conector limita as consultas a {self.config.orcamento} a cada "
                f"{janela:.0f} segundos, para não sobrecarregar o portal, e esse limite foi atingido. "
                f"Tente de novo em {espera} segundos"
            )
        self._recentes.append(agora)

    # -------------------------------------------------------------- cache

    def _do_cache(self, chave: str) -> Any:
        item = self._cache.get(chave)
        if item and time.monotonic() - item[0] < self.config.validade_cache_s:
            self._cache.move_to_end(chave)
            return item[1]
        if item:
            del self._cache[chave]
        return None

    def _guardar(self, chave: str, valor: Any) -> None:
        self._cache[chave] = (time.monotonic(), valor)
        self._cache.move_to_end(chave)
        while len(self._cache) > self.config.itens_cache:
            self._cache.popitem(last=False)

    # -------------------------------------------------------------- requisição

    async def _requisitar(self, metodo: str, caminho: str, corpo: dict | None = None) -> tuple[Any, bool]:
        """Faz (ou reaproveita do cache) uma requisição. Devolve (dados, veio_do_cache)."""
        url = f"{API}{caminho}"
        chave = f"{metodo} {url} {json.dumps(corpo, sort_keys=True, ensure_ascii=False) if corpo else ''}"
        salvo = self._do_cache(chave)
        if salvo is not None:
            return salvo, True
        if self.bloqueado_ate():
            raise self._erro_bloqueio()

        restante = self.restante()
        if restante is not None and restante <= 1:
            raise self._erro_prazo()
        try:
            await asyncio.wait_for(self._fila.acquire(), timeout=restante)
        except (asyncio.TimeoutError, TimeoutError):
            raise self._erro_prazo() from None
        try:
            if self.bloqueado_ate():
                raise self._erro_bloqueio()
            self._checar_orcamento()
            pausa = self._ultima + self.config.intervalo_s + random.uniform(0, self.config.variacao_s) - time.monotonic()
            restante = self.restante()
            if pausa > 0:
                if restante is not None and pausa >= restante - 1:
                    raise self._erro_prazo()
                await asyncio.sleep(pausa)
            restante = self.restante()
            limite = self.config.timeout_s if restante is None else min(self.config.timeout_s, restante - 0.5)
            if limite <= 1:
                raise self._erro_prazo()
            self._ultima = time.monotonic()
            self.requisicoes += 1
            try:
                if metodo == "GET":
                    coro = self._t.get(url, limite)
                else:
                    coro = self._t.post(url, corpo or {}, limite)
                dados = await asyncio.wait_for(coro, timeout=limite)
            except ConsultaBloqueada as e:
                self._bloqueado_ate = time.time() + self.config.pausa_bloqueio_min * 60
                raise self._erro_bloqueio(str(e)) from None
            except (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException):
                if self.restante() is not None and self.restante() <= 1.5:
                    raise self._erro_prazo() from None
                raise ConsultaFalhou(
                    f"o portal do CJF demorou mais de {limite:.0f} segundos para responder e a consulta "
                    "foi cancelada; o site pode estar lento ou fora do ar"
                ) from None
            except httpx.HTTPError as e:
                raise ConsultaFalhou(f"não foi possível conectar ao portal do CJF ({type(e).__name__}: {e})") from None
            finally:
                self._ultima = time.monotonic()
        finally:
            self._fila.release()
        self._guardar(chave, dados)
        return dados, False

    async def _get(self, caminho: str) -> Any:
        return (await self._requisitar("GET", caminho))[0]

    async def _post(self, caminho: str, corpo: dict) -> Any:
        return (await self._requisitar("POST", caminho, corpo))[0]

    # -------------------------------------------------------------- busca

    @staticmethod
    def montar_corpo(
        termo: str = "",
        *,
        tribunais: str | list[str] | None = None,
        tipos: str | list[str] | None = None,
        orgaos_julgadores: str | list[str] | None = None,
        classes: str | list[str] | None = None,
        ufs: str | list[str] | None = None,
        magistrados: str | list[str] | None = None,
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
                raise ValueError(f"tipo inválido: {t!r}; use acordaos, decisoes_monocraticas ou sumulas")
            if TIPOS_DOCUMENTO[chave] not in tipos_api:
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
            raise ValueError("resultados_por_pagina deve ficar entre 1 e 50")
        if pagina < 1:
            raise ValueError("pagina deve ser 1 ou maior")
        per = periodo(data_inicio, data_fim)

        return {
            "query": termo or "",
            "filters": filtros,
            "sort": ORDENACOES[ordenacao],
            "page_size": por_pagina,
            "current_page": pagina,
            "process_number": numero_processo.strip() or None,
            "decision_date_start": per[0].isoformat() if per else None,
            "decision_date_end": per[1].isoformat() if per else None,
            "date_type": TIPOS_DATA[tipo_data],
            "rapporteurs": [r.upper() for r in _lista(magistrados)],
            "revisors": [],
            "relator_convocado": relator_convocado.strip().upper(),
            "relator_acordaos": [r.upper() for r in _lista(relatores_acordao)],
            "ref_legislativa": referencia_legislativa.strip(),
        }

    async def _buscar(self, caminho: str, corpo: dict) -> Resultado:
        t0 = time.monotonic()
        dados, do_cache = await self._requisitar("POST", caminho, corpo)
        res = Resultado.da_resposta(dados)
        res.tempo_s = None if do_cache else time.monotonic() - t0
        return res

    async def pesquisar(self, termo: str = "", **kwargs: Any) -> Resultado:
        """Busca textual, com os operadores do portal (E, OU, NÃO, ADJ, PROXn, COM, MESMO)."""
        return await self._buscar("/jurisprudencia/pesquisar", self.montar_corpo(termo, **kwargs))

    async def pesquisar_semantica(self, descricao: str, **kwargs: Any) -> Resultado:
        """Busca semântica: o portal só considera os 150 documentos mais próximos."""
        if not descricao.strip():
            raise ValueError("a busca semântica precisa de uma descrição do caso")
        return await self._buscar("/jurisprudencia/pesquisa-semantica", self.montar_corpo(descricao, **kwargs))

    # -------------------------------------------------------------- leitura

    async def documento(self, doc_id: str) -> Decisao:
        if not doc_id.strip():
            raise ValueError("informe o id do documento")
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

    async def localizar(self, numero_ou_id: str, tribunal: str | None = None) -> tuple[Decisao, list[str]]:
        """Acha o documento pelo número CNJ (com ou sem pontuação) ou pelo id.
        Devolve a decisão e os ids dos outros documentos do mesmo processo."""
        alvo = (numero_ou_id or "").strip()
        if not alvo:
            raise ValueError("informe o número do processo ou o id do documento")
        digitos = so_digitos(alvo)
        eh_numero = bool(re.fullmatch(r"[\d.\-/\s]+", alvo))
        if eh_numero and len(digitos) < 7:
            raise ValueError(f"número muito curto para localizar com segurança: {numero_ou_id!r}")
        if not eh_numero:
            return await self.documento(alvo), []
        res = await self.pesquisar(
            "", numero_processo=alvo, tribunais=[tribunal] if tribunal else None, por_pagina=20
        )
        candidatos = [d for d in res.decisoes if so_digitos(d.numero) == digitos] or res.decisoes
        if not candidatos:
            raise ConsultaFalhou(f"nenhum documento encontrado para o processo {numero_ou_id!r}")
        return candidatos[0], [c.doc_id for c in candidatos[1:]]

    async def ler_decisao(
        self,
        numero_ou_id: str,
        tribunal: str | None = None,
        incluir_inteiro_teor: bool = True,
    ) -> Decisao:
        """Localiza a decisão e completa ementa, dispositivo e inteiro teor com os
        campos sem corte. Se o prazo acabar no meio, devolve o que já leu e avisa."""
        d, outros = await self.localizar(numero_ou_id, tribunal)
        campos = ["ementa", "decisao"] + (["inteiro_teor"] if incluir_inteiro_teor else [])
        faltou: list[str] = []
        for campo in campos:
            try:
                texto = await self.campo(d.doc_id, campo)
            except PrazoEsgotado:
                faltou.append(NOMES_CAMPOS[campo])
                continue
            except (ConsultaBloqueada, LimiteAtingido):
                raise
            except ConsultaFalhou:
                continue
            if texto:
                setattr(d, campo, texto)
            elif campo == "decisao":
                pass
        if "dispositivo" not in faltou:
            d.decisao_truncada = False
        if faltou:
            d.avisos.append(
                f"O prazo desta consulta acabou antes de ler: {', '.join(faltou)}. "
                "O que aparece acima é o que o portal devolveu até então; chame de novo para completar "
                "(as partes já lidas ficam guardadas por 10 minutos)."
            )
        if outros:
            d.observacoes = ((d.observacoes + "\n") if d.observacoes else "") + (
                f"Outros documentos do mesmo processo (id): {', '.join(outros)}"
            )
        return d

    async def similares(self, doc_id: str, limite: int = 10) -> list[Decisao]:
        r = await self._get(f"/jurisprudencia/similar/{quote(doc_id, safe='')}")
        return [d for d in Resultado.da_resposta(r).decisoes if d.doc_id != doc_id][: max(1, limite)]

    async def verificar_citacao(self, numero_ou_id: str, trecho: str, tribunal: str | None = None) -> dict:
        """Procura o trecho na ementa, depois no dispositivo, depois no inteiro teor,
        e para no primeiro achado. Tolera acentos, maiúsculas e espaços, mas não
        troca ou omissão de palavras."""
        alvo = normalizar(trecho)
        if not alvo:
            raise ValueError("informe o trecho a verificar")
        d, _ = await self.localizar(numero_ou_id, tribunal)
        conferidos: list[str] = []
        sem_texto: list[str] = []
        nao_lidos: list[str] = []
        achado = None
        for campo in CAMPOS_LEITURA:
            nome = NOMES_CAMPOS[campo]
            try:
                texto = await self.campo(d.doc_id, campo)
            except PrazoEsgotado:
                nao_lidos.append(nome)
                break
            except (ConsultaBloqueada, LimiteAtingido):
                raise
            except ConsultaFalhou:
                texto = ""
            if not texto and campo != "inteiro_teor":
                # o campo individual veio vazio: usa o texto da lista, se houver
                texto = getattr(d, campo) or ""
            if not texto:
                sem_texto.append(nome)
                continue
            conferidos.append(nome)
            if alvo in normalizar(texto):
                achado = nome
                break
        if achado:
            motivo = f"trecho encontrado literalmente no campo '{achado}' publicado no portal do CJF"
        else:
            motivo = (
                "trecho NÃO encontrado nos textos conferidos. Não ponha entre aspas: parafraseie "
                "ou confira no documento original (link do inteiro teor)"
            )
            if nao_lidos:
                motivo += f". O prazo acabou antes de conferir: {', '.join(nao_lidos)}"
        return {
            "valido": bool(achado),
            "campo": achado,
            "motivo": motivo,
            "conferidos": conferidos,
            "sem_texto_no_portal": sem_texto,
            "nao_conferidos_por_prazo": nao_lidos,
            "decisao": d,
        }
