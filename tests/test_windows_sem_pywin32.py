"""O conector precisa carregar no Windows sem o pywin32 (ver _sem_pywin32.py)."""
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]

# A prova no Windows de verdade (instalar e abrir o servidor) é o job "windows" de
# testes.yml, com scripts/teste_instalacao.py.


def test_pywin32_fora_da_instalacao():
    dados = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    assert "pywin32; sys_platform == 'never'" in dados["tool"]["uv"]["override-dependencies"]
    trava = (RAIZ / "uv.lock").read_text(encoding="utf-8")
    assert "{ name = \"pywin32\", marker = \"sys_platform == 'win32'\" }" not in trava
