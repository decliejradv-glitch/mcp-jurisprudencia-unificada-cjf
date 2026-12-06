"""Servidor MCP para a Jurisprudência Unificada do CJF."""
from importlib.metadata import PackageNotFoundError, version

try:  # a versão é definida só no pyproject.toml
    __version__ = version("jurisprudencia-cjf-mcp")
except PackageNotFoundError:  # pragma: no cover — código fora de um pacote instalado
    __version__ = "0.0.0"
