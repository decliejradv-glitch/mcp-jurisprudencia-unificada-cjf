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
from dataclasses import dataclass
from datetime import datetime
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
    "ACORDAO": "ACÓRDÃO",
    "DECISAO_MONOCRATICA": "DECISÃO MONOCRÁTICA",
    "SUMULA": "SÚMULA",
}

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


def data_para_api(data: str, rotulo: str) -> str:
    """Aceita DD/MM/AAAA ou AAAA-MM-DD e devolve AAAA-MM-DD (formato da API)."""
    data = (data or "").strip()
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", data)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", data):
        return data
    raise ValueError(f"{rotulo} inválida: {data!r}; use DD/MM/AAAA ou AAAA-MM-DD")


def _titulo(texto: str) -> str:
    """Caixa de título para nomes, mantendo preposições em minúsculas."""
    minusculas = {"de", "da", "do", "das", "dos", "e", "em"}
    palavras = (texto or "").lower().split()
    return " ".join(
        p if (i and p in minusculas) else p[:1].upper() + p[1:]
        for i, p in enumerate(palavras)
    )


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
        )

    def resumo(self, tamanho_ementa: int = 1200) -> dict:
        """Versão enxuta para listas de resultados."""
        ementa = self.ementa
        if tamanho_ementa and len(ementa) > tamanho_ementa:
            ementa = ementa[:tamanho_ementa].rsplit(" ", 1)[0] + " […]"
        d = {
            "doc_id": self.doc_id,
            "tribunal": self.tribunal,
            "tipo": self.tipo,
            "numero": self.numero,
            "classe": self.classe,
            "relator": self.relator,
            "orgao_julgador": self.orgao_julgador,
            "data_julgamento": self.data_julgamento,
            "data_publicacao": self.data_publicacao,
            "ementa": ementa,
        }
        if self.relator_para_acordao:
            d["relator_para_acordao"] = self.relator_para_acordao
        if self.representativo_controversia:
            d["representativo_controversia"] = True
        if self.precedente_relevante:
            d["precedente_relevante"] = True
        return d

    def completo(self) -> dict:
        d = self.resumo(tamanho_ementa=0)
        d.update(
            {
                "classe_sigla": self.classe_sigla,
                "relator_convocado": self.relator_convocado,
                "orgao_origem": self.orgao_origem,
                "uf": self.uf,
                "fonte_publicacao": self.fonte_publicacao,
                "decisao": self.decisao,
                "referencia_legislativa": self.referencia_legislativa,
                "observacoes": self.observacoes,
                "inteiro_teor_disponivel": bool(self.inteiro_teor),
                "url_inteiro_teor": self.url_inteiro_teor or None,
                "citacao_abnt": self.citacao_abnt(),
            }
        )
        return {k: v for k, v in d.items() if v not in ("", None)}

    def citacao_abnt(self) -> str:
        """Referência no padrão usual de jurisprudência (ABNT NBR 6023)."""
        nome = TRIBUNAIS.get(self.tribunal, self.tribunal or "Conselho da Justiça Federal")
        cabeca = f"BRASIL. {nome}"
        if self.orgao_julgador and self.orgao_julgador.upper() != self.tribunal:
            cabeca += f" ({_titulo(self.orgao_julgador)})"
        partes = [cabeca + "."]
        identificacao = " ".join(x for x in (_titulo(self.classe) or self.tipo.title(), self.numero) if x)
        if identificacao:
            partes.append(identificacao + ".")
        relator = self.relator_para_acordao or self.relator
        if relator:
            rotulo = "Relator(a) para o acórdão" if self.relator_para_acordao else "Relator(a)"
            partes.append(f"{rotulo}: {_titulo(relator)}.")
        if self.data_julgamento:
            partes.append(f"Julgado em {self.data_julgamento}.")
        if self.fonte_publicacao:
            partes.append(f"Publicação: {self.fonte_publicacao}.")
        elif self.data_publicacao:
            partes.append(f"Publicado em {self.data_publicacao}.")
        return " ".join(partes)


@dataclass
class Resultado:
    total: int
    total_exato: bool
    decisoes: list[Decisao]
    agregacoes: dict[str, list[dict]]
    limite_semantico: int | None = None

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
