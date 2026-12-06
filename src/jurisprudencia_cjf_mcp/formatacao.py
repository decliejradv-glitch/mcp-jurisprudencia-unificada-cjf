"""Texto devolvido ao modelo, no layout do padrão comum v1 (itens 2, 3, 4 e 6).

Cabeçalho -> tempo -> linha de filtros -> sintaxe do portal -> fichas ->
fecho com fonte e link -> lembrete das regras.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from jurisprudencia_cjf_mcp.models import NOMES_TIPOS, TIPOS_DOCUMENTO, TRIBUNAIS, Decisao, Resultado, normalizar, periodo
from jurisprudencia_cjf_mcp.resumir import resumir, resumo_ementa

NOME_PORTAL = "Jurisprudência Unificada do CJF"
URL_PORTAL = "https://jurisprudencia.cjf.jus.br"
TRIBUNAL_PADRAO = "TRF1"

SINTAXE_TEXTUAL = (
    "Neste portal, espaço entre palavras = E; use ADJ ou aspas para expressão exata, OU para "
    "alternativas, NÃO para excluir; não há truncamento por radical ($ ou *)."
)
SINTAXE_SEMANTICA = (
    "Busca semântica: o portal lê a descrição pelo sentido, sem operadores (E, OU, ADJ e aspas "
    "não têm efeito), e só considera os 150 documentos mais próximos."
)

REGRAS = [
    "(a) Use somente o que as ferramentas devolveram. Não invente julgados, números, datas, relatores, valores ou teses.",
    "(b) Sem deduções: não deduza comarca, vara, origem, valor ou resultado a partir do número do processo ou de "
    "qualquer outro dado. Não afirme tendência, padrão ou \"o tribunal entende\" que não esteja escrito numa ementa; "
    "relate o que cada julgado diz.",
    "(c) Filtros só a pedido. Num pedido genérico, busque sem filtros além do tribunal padrão (TRF1); se um filtro "
    "ajudaria, sugira-o à pessoa em vez de aplicá-lo. Informe sempre a linha de filtros.",
    "(d) Pesquise com as palavras da pessoa, sem acrescentar termos. Para refinar, sugira.",
    "(e) Zero resultados: diga que não houve resultado com aqueles critérios e sugira reformulações (sinônimos com o "
    "operador certo, menos filtros, outra ferramenta). Não refaça buscas por conta própria.",
    "(f) Conhecimento de fora do portal só numa seção com o título \"Fora do portal (conhecimento do Claude, "
    "conferir)\". Argumentos, distinções e estratégia para o caso só numa seção \"Análise do Claude (não consta do "
    "portal)\".",
    "(g) Antes de pôr um trecho entre aspas numa peça, use verificar_citacao_cjf.",
    "(h) Em erro, bloqueio ou limite: não insista, não invente, responda com o que já tem e informe o horário para "
    "tentar de novo.",
]

POLITICA_CITACAO = (
    "Citação: o portal publica a citação pelo botão \"Copiar citação\", montada no site a partir dos dados do "
    "documento; o conector a reproduz com a mesma regra e a entrega como \"Citação oficial\". Transcreva-a "
    "literalmente, sem completar, corrigir ou reformatar nada, nem converter para ABNT. Se um resultado vier sem "
    "citação, diga isso e não monte uma."
)

INSTRUCOES = (
    f"Pesquisa na {NOME_PORTAL} ({URL_PORTAL}), base oficial que reúne TRF1 a TRF6, STJ, STF, TNU, Turmas "
    "Recursais e o Colegiado do CJF. O conector consulta o TRF1 por padrão; peça tribunais=[] para todos. "
    "Ferramentas: buscar_jurisprudencia_cjf (busca textual com operadores), busca_semantica_cjf (descrição do caso "
    "em linguagem natural), ler_decisao_cjf (documento completo), buscar_similares_cjf, verificar_citacao_cjf e "
    "listar_tribunais_cjf. Faça uma chamada por vez, nunca em paralelo.\n"
    + SINTAXE_TEXTUAL
    + "\nREGRAS DE PRECISÃO:\n"
    + "\n".join(REGRAS)
    + "\n"
    + POLITICA_CITACAO
    + " Ementas longas vêm com o começo e o final e um aviso de trecho omitido PELO CONECTOR, não pelo portal: "
    "nunca diga que o portal cortou a ementa."
)

LEMBRETE = "Regras do conector para a resposta: " + " ".join(REGRAS) + " " + POLITICA_CITACAO


@dataclass
class Filtros:
    termo: str = ""
    semantica: bool = False
    tribunais: list[str] | None = None  # None = padrão (TRF1); [] = todos
    tipo: list[str] = field(default_factory=list)
    orgaos_julgadores: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    ufs: list[str] = field(default_factory=list)
    magistrados: list[str] = field(default_factory=list)
    numero_processo: str = ""
    data_inicio: str = ""
    data_fim: str = ""
    tipo_data: str = "julgamento"
    referencia_legislativa: str = ""
    ordenacao: str = "relevancia"

    def descrever(self) -> str:
        rotulo_termo = "Descrição pesquisada" if self.semantica else "Termo pesquisado"
        termo = f"{rotulo_termo}: {self.termo.strip()}. " if self.termo.strip() else "Sem termo de pesquisa. "
        tipos = []
        for t in self.tipo:
            valor = TIPOS_DOCUMENTO.get(normalizar(t).upper().replace(" ", "_"))
            if valor and NOMES_TIPOS[valor] not in tipos:
                tipos.append(NOMES_TIPOS[valor])
        tipo = f"Tipo: {', '.join(tipos) if tipos else 'todos (acórdãos, decisões monocráticas e súmulas)'}. "
        f: list[str] = []
        if self.tribunais is None:
            f.append(
                f'Tribunal: {TRIBUNAL_PADRAO} (padrão do conector; peça "todos os tribunais" para ampliar)'
            )
        elif self.tribunais:
            f.append(f"Tribunal: {', '.join(t.upper() for t in self.tribunais)}")
        if self.orgaos_julgadores:
            f.append(f"Órgão julgador: {', '.join(o.upper() for o in self.orgaos_julgadores)}")
        if self.classes:
            f.append(f"Classe: {', '.join(c.upper() for c in self.classes)}")
        if self.ufs:
            f.append(f"UF de origem: {', '.join(u.upper() for u in self.ufs)}")
        if self.magistrados:
            f.append(f"Relator(a): {', '.join(m.upper() for m in self.magistrados)}")
        if self.numero_processo.strip():
            f.append(f"Processo: {self.numero_processo.strip()}")
        per = periodo(self.data_inicio, self.data_fim)
        if per:
            qual = "publicação" if self.tipo_data == "publicacao" else "julgamento"
            completada = []
            if not self.data_inicio.strip():
                completada.append("data inicial completada pelo conector")
            if not self.data_fim.strip():
                completada.append("data final completada pelo conector com a data de hoje")
            extra = f" ({'; '.join(completada)})" if completada else ""
            f.append(f"Data de {qual}: de {per[0]:%d/%m/%Y} a {per[1]:%d/%m/%Y}{extra}")
        if self.referencia_legislativa.strip():
            f.append(
                f"Referência legislativa: {self.referencia_legislativa.strip()} (índice manual, cobertura parcial)"
            )
        ordem = {"recentes": "mais recentes primeiro", "antigos": "mais antigos primeiro"}.get(self.ordenacao)
        sufixo = f" Ordenação: {ordem}." if ordem else ""
        if not f:
            return f"{termo}{tipo}Sem filtros: busca em todo o portal.{sufixo}"
        return f"{termo}{tipo}**Filtros aplicados:** {'; '.join(f)}.{sufixo}"


def _marcadores(d: Decisao) -> str:
    m = []
    if d.representativo_controversia:
        m.append("representativo de controvérsia")
    if d.precedente_relevante:
        m.append("precedente relevante")
    return ", ".join(m)


def ficha(d: Decisao, n: int | None, *, tamanho_maximo_ementa: int, modo: str = "completo", completa: bool = False) -> str:
    """Ficha de um julgado: rótulos padrão, na ordem padrão, omitindo os vazios."""
    titulo = f"### {n}. Processo {d.numero or '(sem número)'}" if n is not None else f"## Processo {d.numero or '(sem número)'}"
    linhas = [titulo]

    def add(rotulo: str, valor: str | None) -> None:
        if valor:
            linhas.append(f"- **{rotulo}:** {valor}")

    add("Tribunal", f"{d.tribunal} ({TRIBUNAIS[d.tribunal]})" if d.tribunal in TRIBUNAIS else d.tribunal)
    add("Classe", d.classe)
    add("Tipo de documento", d.tipo)
    add("Relator(a)", d.relator)
    add("Relator(a) para o acórdão", d.relator_para_acordao)
    if completa:
        add("Relator(a) convocado(a)", d.relator_convocado)
    add("Órgão julgador", d.orgao_julgador)
    if completa:
        add("Órgão de origem", d.orgao_origem)
    add("UF de origem", d.uf)
    add("Data do julgamento", d.data_julgamento)
    pub = d.data_publicacao
    if d.fonte_publicacao:
        pub = f"{pub} ({d.fonte_publicacao})" if pub else d.fonte_publicacao
    add("Data de publicação", pub)
    add("Marcadores do portal", _marcadores(d))
    citacao = d.citacao_do_portal()
    if citacao:
        linhas.append(
            "- **Citação oficial (formato do botão \"Copiar citação\" do portal, transcrever literalmente):** "
            + citacao
        )
    else:
        linhas.append("- **Citação oficial:** o portal não tem dados para montar a citação deste documento. Não monte uma.")
    if d.ementa:
        if modo == "resumo":
            texto, rotulo = resumo_ementa(d.ementa), "Ementa (cabeçalho e parte final, como publicadas no portal):"
        else:
            texto, rotulo = resumir(d.ementa, tamanho_maximo_ementa), "Ementa, como publicada no portal:"
        linhas.append(f"- **{rotulo}**\n\n> " + texto.replace("\n", "\n> ") + "\n")
    else:
        linhas.append("- **Ementa:** o portal não traz texto de ementa para este documento.")
    if d.url_inteiro_teor:
        add("Inteiro teor", f"{d.url_inteiro_teor} (consulta pública do tribunal; o link pode abrir a página de busca do processo)")
    add("id", f"{d.doc_id} (para ler_decisao_cjf, buscar_similares_cjf e verificar_citacao_cjf)")
    return "\n".join(linhas)


def cabecalho(res: Resultado, pagina: int, por_pagina: int, semantica: bool = False) -> str:
    total = res.total
    if semantica:
        total = min(total, res.limite_semantico or 150)
    if not res.decisoes:
        return ""
    inicio = (pagina - 1) * por_pagina + 1
    fim = inicio + len(res.decisoes) - 1
    paginas = max(1, math.ceil(total / por_pagina)) if total else 1
    if not res.total_exato:
        qtd = f"**Mais de {total} julgados encontrados** (o portal só informa um total aproximado)"
        pag = f"(página {pagina}; o número exato de páginas não é informado)"
    else:
        qtd = f"**{total} julgado(s) encontrado(s)**"
        pag = f"(página {pagina} de {paginas})"
    recorte = " entre os 150 mais próximos da descrição" if semantica else ""
    linha = f"{qtd}{recorte} no portal da {NOME_PORTAL}. Mostrando {inicio} a {fim} {pag}."
    if res.tempo_s is None:
        tempo = "Resultado reaproveitado de uma consulta recente (sem nova consulta ao portal)."
    else:
        tempo = f"Consulta ao portal: {res.tempo_s:.1f} s."
    return f"{linha}\n{tempo}"


_NOMES_AGREGACOES = {
    "TRIBUNAL": "Tribunal",
    "TIPO_DOCUMENTO": "Tipo de documento",
    "ORGAO_JULGADOR": "Órgão julgador",
    "CLASSE": "Classe",
    "UF": "UF de origem",
    "RELATOR": "Relator(a)",
}


def contagens(res: Resultado, semantica: bool = False) -> str:
    grupos = [(k, v) for k, v in res.agregacoes.items() if v]
    if not grupos:
        return "## Contagens\nO portal não trouxe contagens para esta busca."
    escopo = "do recorte de 150 da busca semântica" if semantica else "para toda a busca (não só esta página)"
    partes = [f"## Contagens do portal {escopo}", "Os nomes abaixo são os que o portal usa nos filtros."]
    for nome, lista in grupos:
        itens = "; ".join(f"{x['valor']} ({x['quantidade']})" for x in lista[:15])
        resto = f"; e mais {len(lista) - 15}" if len(lista) > 15 else ""
        partes.append(f"- **{_NOMES_AGREGACOES.get(nome, nome.replace('_', ' ').capitalize())}:** {itens}{resto}")
    return "\n".join(partes)


def zero_resultados(filtros: Filtros) -> str:
    alternativa = (
        "a busca textual buscar_jurisprudencia_cjf com as palavras-chave"
        if filtros.semantica
        else "a busca_semantica_cjf, descrevendo o caso em linguagem natural"
    )
    ampliar = " e ampliar para todos os tribunais (tribunais=[])" if filtros.tribunais is None else ""
    return (
        f"Nenhum julgado encontrado no portal da {NOME_PORTAL} com esses critérios. "
        "Informe isso à pessoa e sugira reformulações, sem refazer a busca por conta própria: "
        "sinônimos ligados por OU, expressão exata com ADJ ou aspas, menos filtros"
        f"{ampliar}, ou {alternativa}."
    )


def fecho() -> str:
    return (
        f"Fonte: {NOME_PORTAL} ({URL_PORTAL}). Ver a busca no site: {URL_PORTAL}/?tribunal=trf1 "
        "(refaça o termo e os filtros na tela de busca)."
    )


def busca(res: Resultado, filtros: Filtros, *, pagina: int, por_pagina: int, modo: str,
          tamanho_maximo_ementa: int, com_contagens: bool) -> str:
    sintaxe = SINTAXE_SEMANTICA if filtros.semantica else SINTAXE_TEXTUAL
    if not res.decisoes:
        partes = [zero_resultados(filtros), filtros.descrever(), sintaxe]
        if res.tempo_s is None:
            partes.insert(1, "Resultado reaproveitado de uma consulta recente (sem nova consulta ao portal).")
    else:
        inicio = (pagina - 1) * por_pagina + 1
        fichas = [
            ficha(d, inicio + i, tamanho_maximo_ementa=tamanho_maximo_ementa, modo=modo)
            for i, d in enumerate(res.decisoes)
        ]
        partes = [cabecalho(res, pagina, por_pagina, filtros.semantica), filtros.descrever(), sintaxe, *fichas]
    if com_contagens:
        partes.append(contagens(res, filtros.semantica))
    partes += [fecho(), LEMBRETE]
    return "\n\n".join(partes)


def similares(docs: list[Decisao], doc_id: str, *, modo: str, tamanho_maximo_ementa: int, tempo_s: float | None) -> str:
    if not docs:
        corpo = (
            f"O portal não devolveu julgados similares ao documento {doc_id}. Informe isso à pessoa; "
            "não faça outras buscas por conta própria."
        )
        return "\n\n".join([corpo, fecho(), LEMBRETE])
    tempo = (
        "Resultado reaproveitado de uma consulta recente (sem nova consulta ao portal)."
        if tempo_s is None
        else f"Consulta ao portal: {tempo_s:.1f} s."
    )
    cab = (
        f"**{len(docs)} julgado(s) similar(es)** ao documento {doc_id}, segundo o recurso \"similares\" do portal "
        f"da {NOME_PORTAL}.\n{tempo}\nSem filtros: a semelhança é calculada pelo portal sobre toda a base."
    )
    fichas = [ficha(d, i + 1, tamanho_maximo_ementa=tamanho_maximo_ementa, modo=modo) for i, d in enumerate(docs)]
    return "\n\n".join([cab, *fichas, fecho(), LEMBRETE])


def decisao_completa(d: Decisao, *, a_partir_de: int = 0, tamanho: int = 30000, incluir_inteiro_teor: bool = True) -> str:
    partes = [ficha(d, None, tamanho_maximo_ementa=10**9, completa=True)]
    if d.decisao:
        partes.append("**Dispositivo (decisão), como publicado no portal:**\n\n> " + d.decisao.replace("\n", "\n> "))
    if d.referencia_legislativa:
        partes.append("**Referência legislativa (índice do portal):**\n" + d.referencia_legislativa)
    if d.observacoes:
        partes.append("**Observações:**\n" + d.observacoes)
    if incluir_inteiro_teor:
        if d.inteiro_teor:
            texto = d.inteiro_teor
            parte = texto[a_partir_de : a_partir_de + tamanho]
            fim = a_partir_de + len(parte)
            if fim < len(texto):
                rodape = (
                    f"[Parte de {a_partir_de} a {fim} de {len(texto)} caracteres. Para continuar, chame "
                    f"ler_decisao_cjf de novo com a_partir_de={fim}.]"
                )
            else:
                rodape = f"[Fim do inteiro teor: {len(texto)} caracteres.]"
            partes.append("**Inteiro teor (texto do portal):**\n\n" + parte + "\n\n" + rodape)
        else:
            partes.append(
                "**Inteiro teor:** o portal não fornece o texto do inteiro teor deste documento; use o link acima."
            )
    for aviso in d.avisos:
        partes.append(f"**Aviso do conector:** {aviso}")
    partes += [fecho(), LEMBRETE]
    return "\n\n".join(partes)


def verificacao(r: dict) -> str:
    d: Decisao = r["decisao"]
    linhas = [
        f"## Verificação de citação: processo {d.numero or d.doc_id}",
        f"- **Válido:** {'sim' if r['valido'] else 'não'}",
        f"- **Campo onde achou:** {r['campo']}" if r["campo"] else "- **Campo onde achou:** nenhum",
        f"- **Motivo:** {r['motivo']}.",
        "- **Cobertura (textos de fato conferidos):** "
        + (", ".join(r["conferidos"]) if r["conferidos"] else "nenhum texto disponível"),
    ]
    if r["sem_texto_no_portal"]:
        linhas.append(f"- **Sem texto no portal:** {', '.join(r['sem_texto_no_portal'])}")
    if r["nao_conferidos_por_prazo"]:
        linhas.append(f"- **Não conferidos (prazo esgotado):** {', '.join(r['nao_conferidos_por_prazo'])}")
    citacao = d.citacao_do_portal()
    if citacao:
        linhas.append(
            "- **Citação oficial (formato do botão \"Copiar citação\" do portal, transcrever literalmente):** "
            + citacao
        )
    if d.url_inteiro_teor:
        linhas.append(f"- **Inteiro teor:** {d.url_inteiro_teor}")
    linhas.append(f"- **id:** {d.doc_id}")
    return "\n".join(linhas) + "\n\n" + fecho()
