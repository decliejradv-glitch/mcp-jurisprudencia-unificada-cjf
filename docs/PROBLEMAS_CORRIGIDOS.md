# Problemas corrigidos

Registro dos problemas encontrados ao publicar, instalar e usar o conector, com a causa e a
correção de cada um. As mudanças de código também estão no [CHANGELOG](../CHANGELOG.md).

## 1. Instalação pelo `.mcpb` falhava no Windows (os error 32)

- **Versão afetada:** 0.2.0. **Corrigido em:** 0.2.1 (PR #2).
- **Sintoma:** ao clicar em "Instalar", o Claude Desktop mostrava "Não foi possível instalar a
  extensão … Failed to build `jurisprudencia-cjf-mcp` … failed to remove directory … O arquivo já
  está sendo usado por outro processo. (os error 32)".
- **Causa:** o uv compilava o próprio conector como pacote Python durante a instalação. Para isso
  baixava a ferramenta de compilação (`uv_build`) para uma pasta temporária e, ao apagá-la, o
  Windows (normalmente o antivírus examinando o arquivo recém-baixado) ainda segurava o arquivo.
- **Correção:** o projeto deixou de ser compilado (`[tool.uv] package = false` no
  `pyproject.toml`). O uv instala só as dependências, e o novo `servidor.py` roda o código direto
  de `src/`. A versão passa a ser lida do `pyproject.toml` quando o pacote não está instalado.
  Sem compilação, essa etapa não existe mais.
- **Se aconteceu com a 0.2.0:** instale a 0.2.1. Na máquina em que o erro apareceu, a instalação
  foi concluída sincronizando as dependências dentro da pasta da extensão; não clique em
  "Instalar" de novo sobre ela.

## 1b. Instalação pelo `.mcpb` ainda falhava no Windows, agora no `pywin32` (os error 32)

- **Versão afetada:** 0.2.1. **Corrigido em:** 0.2.2.
- **Sintoma:** "uv exited with code 2: Failed to install: pywin32-312-cp314-cp314-win_amd64.whl …
  failed to remove directory …\.venv\Lib\site-packages\pywin32-312.data: O arquivo já está
  sendo usado por outro processo. (os error 32)", num Windows recém-configurado.
- **Causa:** o SDK do MCP pede o pacote `pywin32` no Windows. Ele é o único das dependências que
  traz programas e DLLs próprios numa pasta `.data`, que o uv move e depois apaga; o antivírus,
  examinando as DLLs recém-copiadas, segurava a pasta. É a mesma família de erro do item 1. O uv
  também escolheu o Python 3.14, o mais novo.
- **Correção:** o `pywin32` saiu da instalação (`override-dependencies` no `pyproject.toml`). O
  SDK só o usa do lado cliente, para controlar processos que ele mesmo abre, e este conector é só
  servidor; `src/jurisprudencia_cjf_mcp/_sem_pywin32.py` faz o SDK carregar sem ele, no mesmo
  estado em que já roda no Mac e no Linux. Nenhuma dependência restante tem pasta `.data`. O
  Python ficou fixo no 3.13 (`.python-version`) e saiu o extra `[cli]` do SDK. Um job no Windows
  de verdade (`windows`, em `testes.yml`) passou a instalar do zero e abrir o servidor a cada
  mudança.
- **Se aconteceu com a 0.2.1:** em Configurações > Extensões, remova a extensão que ficou pela
  metade (se aparecer) e instale a 0.2.2.

## 2. Ementa longa perdia o final

- **Corrigido em:** 0.2.0.
- **Causa:** a ementa era cortada só no fim, e o dispositivo e os valores, que ficam no final,
  sumiam.
- **Correção:** o corte guarda 60% do início e 40% do fim, com um aviso de quantos caracteres do
  meio foram omitidos e de como pedir a ementa inteira.

## 3. Zero resultados fazia o modelo inventar buscas

- **Corrigido em:** 0.2.0.
- **Causa:** diante de zero resultados, o modelo refazia a busca sozinho, acrescentando termos e
  filtros que a pessoa não pediu.
- **Correção:** o aviso de zero resultados manda informar a pessoa e sugerir reformulações
  (sinônimos com OU, expressão exata, menos filtros, outro tipo de busca) sem refazer a busca por
  conta própria. As regras ao modelo também proíbem acrescentar termos ou filtros não pedidos.

## 4. Citação montada pelo conector em vez da oficial

- **Corrigido em:** 0.2.0.
- **Causa:** a 0.1.0 montava uma referência no estilo ABNT própria, diferente da que o portal
  oferece.
- **Correção:** a API não devolve citação pronta; o botão "Copiar citação" do portal monta o texto
  no navegador. O conector reproduz a mesma regra e a apresenta como "Citação oficial". Detalhes
  em [ENGENHARIA_REVERSA.md](ENGENHARIA_REVERSA.md), parte 4.

## 5. Descrição duplicada na busca semântica

- **Corrigido em:** 0.2.0.
- **Correção:** removida a expressão solta repetida na descrição da ferramenta de busca semântica.

## 6. Teste no portal real falhava no GitHub Actions

- **Corrigido em:** 0.2.0.
- **Causa:** o portal do CJF não responde a acessos vindos dos servidores do GitHub; a conexão
  expira.
- **Correção:** o `scripts/teste_real.py` detecta que o portal está inacessível e, no GitHub
  Actions, emite um aviso em vez de falhar. O teste real deve ser rodado num computador no
  Brasil (`uv run python scripts/teste_real.py`).

## 7. Ramificação principal sem proteção

- **Corrigido em:** 06/12/2026 (configuração do repositório, não do código).
- **Sintoma:** o GitHub avisava "Sua ramificação principal não está protegida".
- **Correção:** criada a regra "Proteger main", que vale para a ramificação padrão, impede
  exclusão e push forçado e exige que a verificação `testes` passe antes do merge.

## 8. Claude Desktop da Microsoft Store não achava o Python (instalação manual)

- **Afetava:** a instalação manual (0.1.0).
- **Causa:** a versão da Microsoft Store guarda a configuração em
  `%LOCALAPPDATA%\Packages\Claude_…\LocalCache\Roaming\Claude\` e redireciona a pasta AppData, e
  o Python baixado pelo uv ficava num lugar que o aplicativo não enxergava.
- **Correção:** apontar `UV_PYTHON_INSTALL_DIR` (no bloco `env` da configuração) para uma pasta
  fora de AppData, como já explica o README. Com o instalador `.mcpb`, isso não é necessário.
