"""Servidor MCP para a Jurisprudência Unificada do CJF."""
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def _versao() -> str:
    """A versão é definida só no pyproject.toml.

    Instalado como pacote, vem dos metadados. Rodando direto de ``src/`` (como faz o
    instalador .mcpb, que não compila o pacote para evitar falhas no Windows), é lida
    do próprio pyproject.toml.
    """
    try:
        return version("jurisprudencia-cjf-mcp")
    except PackageNotFoundError:
        pass
    try:
        import tomllib

        pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
        return tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]
    except Exception:  # pragma: no cover
        return "0.0.0"


__version__ = _versao()
