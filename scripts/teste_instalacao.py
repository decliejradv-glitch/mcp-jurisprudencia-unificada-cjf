"""Abre o servidor do jeito que o Claude Desktop abre o .mcpb e confere se ele responde.

Roda o mesmo comando do manifest.json (uv run ... python servidor.py), faz o aperto de
mão do MCP e pede a lista de ferramentas. Não consulta o portal do CJF.

Uso: uv run python scripts/teste_instalacao.py
"""
import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ESPERADAS = {
    "buscar_jurisprudencia_cjf",
    "busca_semantica_cjf",
    "ler_decisao_cjf",
    "buscar_similares_cjf",
    "verificar_citacao_cjf",
    "listar_tribunais_cjf",
}


def main() -> int:
    manifest = json.loads((RAIZ / "manifest.json").read_text(encoding="utf-8"))
    cfg = manifest["server"]["mcp_config"]
    args = [a.replace("${__dirname}", str(RAIZ)) for a in cfg["args"]]
    proc = subprocess.Popen(
        [cfg["command"], *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=sys.stderr,
        text=True,
        encoding="utf-8",
    )

    def enviar(msg: dict) -> None:
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()

    def receber() -> dict:
        linha = proc.stdout.readline()
        if not linha:
            raise SystemExit("o servidor fechou sem responder")
        return json.loads(linha)

    try:
        enviar({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "teste-instalacao", "version": "1"}}})
        print("servidor:", receber()["result"]["serverInfo"])
        enviar({"jsonrpc": "2.0", "method": "notifications/initialized"})
        enviar({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        nomes = {t["name"] for t in receber()["result"]["tools"]}
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
    faltando = ESPERADAS - nomes
    if faltando:
        print("faltam ferramentas:", sorted(faltando))
        return 1
    print("ok:", len(nomes), "ferramentas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
