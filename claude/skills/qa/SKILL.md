---
name: qa
description: Roda lint (ruff) e testes (pytest) num projeto Python e gera um relatório com os erros e as correções sugeridas. Use quando o usuário digitar /qa <projeto> ou pedir lint + testes + relatório de um projeto Python.
---

# /qa <caminho-do-projeto>

`QA_DIR` é a pasta onde este repositório (qa-python) foi clonado. Troque-a abaixo
pelo caminho real ao instalar o skill.

Se nenhum caminho de projeto for dado, pergunte qual.

1. **Lint e testes (sem IA).** Rode:

   ```
   python QA_DIR/coletar.py <projeto> --instalar
   ```

   `--instalar` coloca ruff e pytest no Python do projeto (a `.venv` dele, se
   existir) caso faltem. Se o projeto não tiver `.venv`, crie uma e passe
   `--python <venv>/Scripts/python.exe` em vez de instalar no Python global.

2. **Relatório (grátis).** Rode:

   ```
   python QA_DIR/relatorio.py <projeto>
   ```

   Ele usa um LLM grátis se houver (Ollama local, ou GROQ_API_KEY /
   GEMINI_API_KEY / OPENROUTER_API_KEY); sem LLM, usa só as correções do ruff.

   Só se o usuário pedir um relatório mais detalhado feito pelo Claude, chame o
   subagente `relatorio-qualidade` em vez disso.

3. Mostre ao usuário o resumo (números de lint e testes), o link para
   `<projeto>/.qa/RELATORIO.md` e os 3 problemas mais importantes.
   Não aplique as correções sem o usuário pedir.
