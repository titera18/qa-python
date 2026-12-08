# QA para projetos Python: lint + testes + relatório com IA grátis

Roda o **ruff** (lint) e o **pytest** (testes) em qualquer projeto Python e gera um
`RELATORIO.md` com cada erro, o motivo e a **correção sugerida** (antes → depois).

O lint e os testes rodam **sem IA**: são ferramentas determinísticas, rápidas e sem custo.
A IA só entra na última etapa, para explicar os erros e sugerir correções, usando um
**LLM grátis** (Ollama local por padrão).

```
 projeto/ ──► coletar.py ──► .qa/resumo.json ──► relatorio.py ──► .qa/RELATORIO.md
              (ruff + pytest)                    (ruff fixes + LLM grátis)
```

## Arquivos

| Arquivo | O que faz |
|---|---|
| `coletar.py` | Roda ruff e pytest e grava os resultados em `<projeto>/.qa/` |
| `relatorio.py` | Lê os resultados e escreve `<projeto>/.qa/RELATORIO.md` |
| `claude/skills/qa/SKILL.md` | Comando `/qa <projeto>` no Claude Code (opcional) |
| `claude/agents/relatorio-qualidade.md` | Alternativa: o relatório feito por um subagente do Claude, em vez do LLM grátis |

## Requisitos

- Python 3.10+
- `ruff` e `pytest` no Python do projeto (o `--instalar` coloca para você)
- Opcional, para as explicações da IA: [Ollama](https://ollama.com) com um modelo de código

```powershell
winget install --id Ollama.Ollama -e
```
```powershell
ollama pull qwen2.5-coder:7b
```

O `qwen2.5-coder:7b` ocupa ~4,7 GB e cabe numa placa de 8 GB. Sem placa de vídeo, ele
também roda no processador, só que mais devagar.

## Instalação

```powershell
git clone https://github.com/titera18/qa-python.git
```

Os comandos abaixo supõem que você está dentro da pasta `qa-python`.

## Uso

### No terminal

1. Rodar lint e testes:

   ```powershell
   python coletar.py C:\projetos\meuapp --instalar
   ```

2. Gerar o relatório:

   ```powershell
   python relatorio.py C:\projetos\meuapp
   ```

3. Abrir `C:\projetos\meuapp\.qa\RELATORIO.md`.

### No Claude Code (opcional)

1. Copie `claude/skills/qa` para `.claude/skills/qa` e
   `claude/agents/relatorio-qualidade.md` para `.claude/agents/`, no seu projeto
   ou em `~/.claude/`.
2. No `SKILL.md` copiado, troque `QA_DIR` pelo caminho onde você clonou este repositório.
3. Digite `/qa C:\projetos\meuapp`.

### Opções do `coletar.py`

| Opção | Efeito |
|---|---|
| `--instalar` | Instala ruff e pytest no interpretador escolhido, se faltarem |
| `--python <caminho>` | Usa outro interpretador (ex.: uma venv fora do projeto) |

Sem `--python`, o script usa a `.venv` (ou `venv`) do projeto. Se não houver, usa o
Python que está rodando o script. Para não instalar nada no Python global, crie uma
venv antes:

```powershell
python -m venv C:\venvs\meuapp
```
```powershell
python coletar.py C:\projetos\meuapp --python C:\venvs\meuapp\Scripts\python.exe --instalar
```

### Variáveis de ambiente do `relatorio.py`

O LLM é escolhido nesta ordem (o primeiro disponível):

| Provedor | Como ativar | Custo | Privacidade |
|---|---|---|---|
| Ollama | Ollama rodando em `localhost:11434` | grátis | o código não sai do PC |
| Groq | `GROQ_API_KEY` | plano grátis | envia trechos do código |
| Gemini | `GEMINI_API_KEY` | plano grátis | envia trechos do código |
| OpenRouter | `OPENROUTER_API_KEY` | modelos `:free` | envia trechos do código |

| Variável | Efeito |
|---|---|
| `QA_LLM=nenhum` | Desliga a IA; o relatório usa só as correções do ruff |
| `QA_LLM=groq` (etc.) | Força um provedor |
| `QA_MODELO=<nome>` | Troca o modelo padrão do provedor |
| `QA_MAX_LLM=<n>` | Máximo de chamadas ao LLM por relatório (padrão 25) |

Para repositórios privados, prefira o Ollama.

## O que vai no relatório

- **Resumo:** total de problemas de lint (e quantos o `ruff check --fix` resolve sozinho)
  e o placar dos testes.
- **Falhas de teste:** mensagem, traceback e, com IA, onde está o erro, a causa e um diff.
  O LLM recebe o código das funções envolvidas, não só o traceback.
- **Problemas de lint:** agrupados por regra e arquivo, ordenados por gravidade:
  - **alta:** bug provável (`F821` nome indefinido, `S110` `except: pass`, erros de sintaxe…)
  - **média:** código morto, `except Exception` genérico…
  - **baixa:** estilo e formatação
- **Correções:** quando o ruff sabe corrigir, o diff vem do próprio ruff (confiável). Nos
  outros casos de gravidade alta ou média, a sugestão vem do LLM.

## Limitações

- **Confira as sugestões da IA.** Um modelo de 7B às vezes inventa nomes de variáveis ou
  "corrige" o teste em vez do código. Quando a sugestão só muda o valor esperado de um
  `assert`, o relatório mostra um aviso **⚠️ Cuidado**.
- Os diffs do ruff são exatos; os do LLM são sugestões.
- Só para Python. Projetos em outras linguagens (ex.: C#) ficam de fora.
- A pasta `.qa/` é criada dentro de cada projeto. Adicione `.qa/` ao `.gitignore`.

## GTX 10xx (Pascal) e Ollama

Com drivers NVIDIA antigos (ex.: 536.67), o Ollama pode travar ao carregar o modelo
na GPU (`exit status 0xc0000005`). Atualizar o driver resolve (testado com 581.57
numa GTX 1070). Se não puder atualizar, force o modo CPU:

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_LLM_LIBRARY", "cpu", "User")
```

## Licença

[MIT](LICENSE)
