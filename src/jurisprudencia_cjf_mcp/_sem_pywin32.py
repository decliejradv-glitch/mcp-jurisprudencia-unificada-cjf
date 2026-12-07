"""Deixa o SDK do MCP rodar no Windows sem o pacote pywin32.

O SDK do MCP exige o pywin32 no Windows, mas só o usa do lado *cliente* (para
controlar processos que ele mesmo abre). Este conector é só servidor e nunca usa
essa parte. Mesmo assim, o pywin32 era o pacote que quebrava a instalação do
.mcpb no Windows: é o único que traz programas e DLLs próprios, e o antivírus
segurava esses arquivos enquanto o uv os instalava ("arquivo já está sendo usado
por outro processo", os error 32).

Por isso o pyproject.toml tira o pywin32 da instalação (override-dependencies),
e este módulo cobre a importação que o SDK faz dele: se o pywin32 não estiver
instalado, o SDK carrega com a parte de controle de processos desligada, que é
exatamente o caminho que ele já segue fora do Windows.
"""
from __future__ import annotations

import importlib.util
import sys
import types

_MODULOS = ("pywintypes", "win32api", "win32con", "win32job")


def preparar() -> None:
    """Carrega o trecho Windows do SDK sem o pywin32. Não faz nada fora do Windows."""
    if sys.platform != "win32" or "mcp.os.win32.utilities" in sys.modules:
        return
    if importlib.util.find_spec("win32job") is not None:
        return  # pywin32 instalado (ex.: instalação manual antiga): segue o normal
    criados = []
    for nome in _MODULOS:
        if nome not in sys.modules:
            sys.modules[nome] = types.ModuleType(nome)
            criados.append(nome)
    try:
        from mcp.os.win32 import utilities
    finally:
        for nome in criados:
            sys.modules.pop(nome, None)
    # Mesmo estado que o SDK usa fora do Windows: sem objetos de processo.
    for nome in _MODULOS:
        setattr(utilities, nome, None)
