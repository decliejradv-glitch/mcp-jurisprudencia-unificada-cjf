"""Modelo de dados e conversões da Jurisprudência Unificada do CJF.

A API do portal devolve documentos no formato do Elasticsearch
(`results.hits[]._source`), com campos em MAIÚSCULAS. Este módulo converte
esses documentos numa estrutura estável para o Claude, sem depender do
layout da página.
"""
from __future__ import annotations

import html as html_lib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Sao_Paulo")

# Códigos aceitos pelo filtro TRIBUNAL. O portal compara sem diferenciar
# maiúsculas/minúsculas (TRF5 e trf5 dão o mesmo resultado), mas grava os
# valores de forma irregular nos documentos ("TRF1", "trf5", "stj").
TRIBUNAIS: dict[str, str] = {
    "TRF1": "Tribunal Regional Federal da 1ª Região",
    "TRF2": "Tribunal Regional Federal da 2ª Região",
    "TRF3": "Tribunal Regional Federal da 3ª Região",
    "TRF4": "Tribunal Regional Federal da 4ª Região",
    "TRF5": "Tribunal Regional Federal da 5ª Região",
    "TRF6": "Tribunal Regional Federal da 6ª Região",
    "STJ": "Superior Tribunal de Justiça",
    "STF": "Supremo Tribunal Federal",
    "TNU": "Turma Nacional de Uniformização dos Juizados Especiais Federais",
    "JEF1": "Turmas Recursais dos Juizados Especiais Federais da 1ª Região",
    "CJF": "Conselho da Justiça Federal",
}

# Rótulos amigáveis -> valor do campo TIPO_DOCUMENTO no índice.
TIPOS_DOCUMENTO: dict[str, str] = {
    "ACORDAOS": "ACÓRDÃO",
    "DECISOES_MONOCRATICAS": "DECISÃO MONOCRÁTICA",
    "SUMULAS": "SÚMULA",
    # aceitos também no singular (versão 0.1)
    "ACORDAO": "ACÓRDÃO",
    "DECISAO_MONOCRATICA": "DECISÃO MONOCRÁTICA",
    "SUMULA": "SÚMULA",
}
NOMES_TIPOS = {"ACÓRDÃO": "acórdãos", "DECISÃO MONOCRÁTICA": "decisões monocráticas", "SÚMULA": "súmulas"}

# Tipo de data do filtro de período.
TIPOS_DATA: dict[str, str] = {
    "julgamento": "DATA_DECISAO",
    "publicacao": "DATA_PUBLICACAO",
}

# Ordenações aceitas pela API: lista de {"field", "order"}; lista vazia é
# relevância. Formatos no estilo Elasticsearch ({"DATA_DECISAO": "desc"})
# são ignorados silenciosamente pelo portal.
ORDENACOES: dict[str, list[dict[str, str]]] = {
    "relevancia": [],
    "recentes": [{"field": "DATA_DECISAO", "order": "desc"}],
    "antigos": [{"field": "DATA_DECISAO", "order": "asc"}],
}

_RE_TAGS = re.compile(r"<[^>]+>")


def limpar_texto(texto: str | None) -> str:
    """Remove marcações HTML e colapsa espaços, preservando quebras de parágrafo."""
    if not texto:
        return ""
    texto = html_lib.unescape(_RE_TAGS.sub("", str(texto)))
    linhas = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in texto.split("\n")]
    texto = "\n".join(linhas)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e com espaços colapsados — para comparação tolerante."""
    texto = unicodedata.normalize("NFD", texto or "")
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    texto = re.sub(r"[“”«»]", '"', texto)
    texto = re.sub(r"[‘’]", "'", texto)
    return re.sub(r"\s+", " ", texto).strip().lower()


def so_digitos(numero: str) -> str:
    return re.sub(r"\D", "", numero or "")


def data_local(valor: str | None) -> str:
    """Converte a data ISO do índice (meia-noite de Brasília em UTC) para DD/MM/AAAA.

    O índice grava a data como meia-noite no horário de Brasília convertida
    para UTC ("...T03:00:00.000Z", ou "...T02:00:00.000Z" na época do horário
    de verão). Cortar a string em "T" funciona hoje, mas a conversão pelo fuso
    é a forma correta para qualquer data histórica.
    """
    if not valor:
        return ""
    try:
        dt = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        return str(valor)
    return dt.astimezone(FUSO).strftime("%d/%m/%Y")


def normalizar_data(valor: str, rotulo: str = "data") -> date:
    """Aceita DD/MM/AAAA, DD-MM-AAAA ou AAAA-MM-DD e recusa datas inexistentes."""
    v = (valor or "").strip()
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", v)
    if m:
        d, mes, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
    elif m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", v):
        a, mes, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        raise ValueError(f"{rotulo} inválida: {valor!r}. Use DD/MM/AAAA (também valem DD-MM-AAAA e AAAA-MM-DD)")
    try:
        return date(a, mes, d)
    except ValueError:
        raise ValueError(f"{rotulo} inexistente: {valor!r}. Confira dia e mês (formato DD/MM/AAAA)") from None


def hoje_em_brasilia() -> date:
    return datetime.now(FUSO).date()


DATA_MINIMA = date(1900, 1, 1)


def periodo(data_inicio: str = "", data_fim: str = "") -> tuple[date, date] | None:
    """Valida o período e completa a ponta que faltar (01/01/1900 ou hoje em Brasília)."""
    if not (data_inicio or "").strip() and not (data_fim or "").strip():
        return None
    ini = normalizar_data(data_inicio, "data_inicio") if (data_inicio or "").strip() else DATA_MINIMA
    fim = normalizar_data(data_fim, "data_fim") if (data_fim or "").strip() else hoje_em_brasilia()
    if ini > fim:
        raise ValueError(
            f"período invertido: a data inicial ({ini:%d/%m/%Y}) é posterior à data final ({fim:%d/%m/%Y})"
        )
    return ini, fim


def data_para_api(data: str, rotulo: str) -> str:
    """Converte para AAAA-MM-DD (formato da API), validando a data."""
    return normalizar_data(data, rotulo).isoformat()


@dataclass
class Decisao:
    doc_id: str
    tribunal: str = ""
    tipo: str = ""
    numero: str = ""
    classe: str = ""
    classe_sigla: str = ""
    relator: str = ""
    relator_para_acordao: str = ""
    relator_convocado: str = ""
    orgao_julgador: str = ""
    orgao_origem: str = ""
    uf: str = ""
    data_julgamento: str = ""
    data_publicacao: str = ""
    fonte_publicacao: str = ""
    ementa: str = ""
    decisao: str = ""
    decisao_truncada: bool = False
    inteiro_teor: str = ""
    referencia_legislativa: str = ""
    observacoes: str = ""
    representativo_controversia: bool = False
    precedente_relevante: bool = False
    url_inteiro_teor: str = ""
    destaques: list[str] | None = None
    score: float | None = None
    # avisos do conector sobre a leitura (ex.: prazo esgotado antes de um campo)
    avisos: list[str] = field(default_factory=list)
    # _source original, para reproduzir regras do portal sem perder dados
    bruto: dict | None = field(default=None, repr=False)

    @classmethod
    def do_hit(cls, hit: dict) -> "Decisao":
        """Monta a decisão a partir de um item de `results.hits`."""
        s = hit.get("_source") or {}
        destaques: list[str] = []
        for trechos in (hit.get("highlight") or {}).values():
            destaques.extend(limpar_texto(t) for t in trechos if t)
        return cls(
            doc_id=str(hit.get("_id") or ""),
            tribunal=str(s.get("TRIBUNAL") or "").upper(),
            tipo=str(s.get("TIPO_DOCUMENTO") or ""),
            numero=str(s.get("PROCESSO_CITACAO") or s.get("PROCESSO") or ""),
            classe=str(s.get("CLASSE") or ""),
            classe_sigla=str(s.get("CLASSE_SIGLA") or ""),
            relator=str(s.get("RELATOR") or ""),
            relator_para_acordao=str(s.get("RELATOR_ACORDAO") or ""),
            relator_convocado=str(s.get("RELATOR_CONVOCADO") or ""),
            orgao_julgador=str(s.get("ORGAO_JULGADOR") or ""),
            orgao_origem=str(s.get("ORGAO_ORIGEM") or s.get("ORIGEM") or ""),
            uf=str(s.get("UF") or ""),
            data_julgamento=data_local(s.get("DATA_DECISAO")),
            data_publicacao=data_local(s.get("DATA_PUBLICACAO_PESQ")),
            fonte_publicacao=limpar_texto(s.get("FONTE_PUBLICACAO")),
            ementa=limpar_texto(s.get("EMENTA")),
            decisao=limpar_texto(s.get("DECISAO")),
            decisao_truncada=bool(s.get("DECISAO_TRUNCADA")),
            inteiro_teor=limpar_texto(s.get("INTEIRO_TEOR"))
            if isinstance(s.get("INTEIRO_TEOR"), str)
            else "",
            referencia_legislativa=limpar_texto(s.get("REF_LEGISLATIVA")),
            observacoes=limpar_texto(s.get("OBSERVACOES")),
            representativo_controversia=str(s.get("REPRESENTATIVO_CONTROVERSIA")) in ("1", "True", "true"),
            precedente_relevante=str(s.get("PRECEDENTE_RELEVANTE")) in ("1", "True", "true"),
            url_inteiro_teor=str(s.get("LINK_INTEIRO_TEOR") or ""),
            destaques=destaques or None,
            score=hit.get("_score"),
            bruto=s,
        )

    def citacao_do_portal(self) -> str:
        """Citação no formato do botão "Copiar citação" do portal.

        A API não traz a citação pronta: o próprio site a monta no navegador a
        partir destes campos (função mapeada no front-end em dez/2026, ver
        docs/ENGENHARIA_REVERSA.md). O conector aplica a mesma regra, sem
        completar, corrigir ou reformatar nenhum dado:
        "(" + partes não vazias unidas por ", " + ".)", com as partes
        classe+número, "Relator(a): ...", órgão, "julgado em DD-MM-AAAA" e a
        fonte de publicação (ou "publicado em DD-MM-AAAA").
        """
        s = self.bruto or {}

        def xt(campo: str) -> str | None:
            v = s.get(campo)
            if v is None:
                return None
            v = str(v).strip()
            return None if not v or v == "Sem Informação" else v

        def data_hifen(campo: str) -> str | None:
            v = xt(campo)
            if not v or len(v) < 10:
                return None
            a, m, d = v[:10].split("-") if v[4:5] == "-" else (None, None, None)
            return f"{d}-{m}-{a}" if a else None

        classe = xt("CLASSE_SIGLA")
        if not classe:
            classe = xt("CLASSE")
            if classe and classe.find(" - ") > 0:
                classe = classe[: classe.find(" - ")]
        numero = xt("PROCESSO_CITACAO") or xt("PROCESSO")
        ident = " ".join(x for x in (classe, numero) if x) or None
        relator = xt("RELATOR_CONVOCADO") or xt("RELATOR_ACORDAO") or xt("RELATOR")
        julgador = xt("ORGAO_JULGADOR")
        if julgador == "CJF":
            julgador = "Colegiado do CJF"
        origem = xt("ORGAO_ORIGEM")
        if origem and julgador and origem.upper() not in ("STF", "STJ"):
            orgao = f"{origem} - {julgador}"
        else:
            orgao = julgador or origem
        julgado = data_hifen("DATA_DECISAO")
        fonte = xt("FONTE_PUBLICACAO")
        if not fonte:
            pub = data_hifen("DATA_PUBLICACAO_PESQ")
            fonte = f"publicado em {pub}" if pub else None
        partes = [
            ident,
            f"Relator(a): {relator}" if relator else None,
            orgao,
            f"julgado em {julgado}" if julgado else None,
            fonte,
        ]
        partes = [p for p in partes if p]
        return f"({', '.join(partes)}.)" if partes else ""


@dataclass
class Resultado:
    total: int
    total_exato: bool
    decisoes: list[Decisao]
    agregacoes: dict[str, list[dict]]
    limite_semantico: int | None = None
    # tempo da consulta ao portal em segundos; None quando veio do cache
    tempo_s: float | None = None

    @classmethod
    def da_resposta(cls, resposta: dict) -> "Resultado":
        res = resposta.get("results") or {}
        total = res.get("total") or {}
        if isinstance(total, dict):
            valor, exato = int(total.get("value") or 0), total.get("relation", "eq") == "eq"
        else:
            valor, exato = int(total or 0), True
        agregacoes: dict[str, list[dict]] = {}
        for nome, ag in (resposta.get("aggregations") or {}).items():
            baldes = (ag or {}).get("buckets")
            if isinstance(baldes, list) and baldes:
                agregacoes[nome] = [
                    {"valor": str(b.get("key")), "quantidade": int(b.get("doc_count") or 0)}
                    for b in baldes
                ]
        return cls(
            total=valor,
            total_exato=exato,
            decisoes=[Decisao.do_hit(h) for h in res.get("hits") or []],
            agregacoes=agregacoes,
            limite_semantico=resposta.get("semantic_limit"),
        )
