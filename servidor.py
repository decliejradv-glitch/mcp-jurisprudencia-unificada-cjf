"""Ponto de entrada do conector: roda o servidor direto de src/, sem instalar o pacote.

Uso: uv run --directory <pasta do conector> python servidor.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from jurisprudencia_cjf_mcp.server import main  # noqa: E402

if __name__ == "__main__":
    main()
