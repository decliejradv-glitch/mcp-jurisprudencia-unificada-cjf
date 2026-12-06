"""Teste no portal real: 1 busca textual, 1 busca semântica, 1 leitura e 1 verificação de citação.

Uso:  uv run python scripts/teste_real.py ["termo da busca"]

Salva as respostas brutas em tests/fixtures/real-*.json (artefato do workflow semanal) e
termina com código 1 se o portal mudou de formato ou recusou as consultas.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jurisprudencia_cjf_mcp import formatacao as fmt  # noqa: E402
from jurisprudencia_cjf_mcp.client import API, CJFClient, Config, ConsultaBloqueada, ConsultaFalhou
from jurisprudencia_cjf_mcp.models import Resultado

SAIDA = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def falhar(msg: str) -> None:
    print(f"FALHOU: {msg}", file=sys.stderr)
    sys.exit(1)


def salvar(nome: str, dados: object) -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    (SAIDA / f"real-{nome}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")


async def main() -> None:
    termo = sys.argv[1] if len(sys.argv) > 1 else "desapropriação ADJ indireta"
    c = CJFClient(config=Config(intervalo_s=1.5, variacao_s=0.5))
    try:
        print(f"1) Busca textual: {termo!r} (TRF1)")
        corpo = c.montar_corpo(termo, tribunais=["TRF1"], por_pagina=5, ordenacao="recentes")
        t0 = time.monotonic()
        try:
            bruto, _ = await c._requisitar("POST", "/jurisprudencia/pesquisar", corpo)
        except ConsultaFalhou as e:
            if isinstance(e, ConsultaBloqueada) or "demorou mais" not in str(e) and "conectar" not in str(e):
                raise
            # O portal não responde a muitos servidores fora do Brasil (como os do
            # GitHub Actions). Isso não indica mudança no portal: avisa e sai sem erro.
            print(f"::warning::Portal do CJF inacessível a partir desta máquina ({e}). "
                  "Rode este teste num computador no Brasil.")
            sys.exit(0 if os.environ.get("GITHUB_ACTIONS") else 2)
        salvar("pesquisar", bruto)
        res = Resultado.da_resposta(bruto)
        print(f"   {res.total} ({'exato' if res.total_exato else 'aproximado'}) em {time.monotonic() - t0:.1f} s")
        if not res.decisoes:
            falhar("a busca textual não trouxe resultados")
        campos = ("PROCESSO", "CLASSE_SIGLA", "RELATOR", "ORGAO_JULGADOR", "DATA_DECISAO", "EMENTA", "FONTE_PUBLICACAO")
        faltando = [k for k in campos if k not in (bruto["results"]["hits"][0].get("_source") or {})]
        if faltando:
            falhar(f"campos ausentes na resposta do portal: {faltando}")
        for d in res.decisoes:
            print(f"   - {d.numero} | {d.classe} | {d.relator} | {d.data_julgamento}")
            print(f"     citação: {d.citacao_do_portal() or '(sem citação)'}")
        if not all(d.citacao_do_portal() for d in res.decisoes):
            falhar("julgado sem dados para a citação")

        print("2) Busca semântica (TRF1)")
        sem, _ = await c._requisitar(
            "POST",
            "/jurisprudencia/pesquisa-semantica",
            c.montar_corpo("imóvel ocupado pelo poder público para obra sem indenização ao proprietário",
                           tribunais=["TRF1"], por_pagina=3),
        )
        salvar("semantica", sem)
        rs = Resultado.da_resposta(sem)
        print(f"   {rs.total} resultado(s); limite semântico: {rs.limite_semantico}")
        if not rs.decisoes:
            falhar("a busca semântica não trouxe resultados")

        alvo = res.decisoes[0]
        print(f"3) Leitura de {alvo.numero} (id {alvo.doc_id[:12]}…)")
        with c.prazo():
            d = await c.ler_decisao(alvo.doc_id)
        print(f"   ementa {len(d.ementa)} caracteres; dispositivo {len(d.decisao)}; inteiro teor {len(d.inteiro_teor)}")
        if not d.ementa:
            falhar("a leitura não trouxe a ementa")
        texto = fmt.decisao_completa(d)
        if "Citação oficial" not in texto:
            falhar("a leitura formatada saiu sem citação")

        trecho = " ".join(d.ementa.split()[:12])
        print(f"4) Verificação de citação: {trecho!r}")
        with c.prazo():
            v = await c.verificar_citacao(alvo.doc_id, trecho)
        print(f"   válido: {v['valido']}; campo: {v['campo']}; conferidos: {v['conferidos']}")
        if not v["valido"]:
            falhar("um trecho literal da ementa não foi confirmado pela verificação")
        print(f"\nOK: {c.requisicoes} requisições ao portal ({API}).")
    finally:
        await c.fechar()


if __name__ == "__main__":
    asyncio.run(main())
