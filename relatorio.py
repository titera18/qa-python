"""
Gera <projeto>/.qa/RELATORIO.md a partir do que coletar.py gravou, sem
depender do Claude.

Funciona em duas camadas:
  1. Sem IA (sempre): lista os erros de lint e as falhas de teste. Para as
     regras que o ruff sabe corrigir sozinho, mostra o diff antes → depois
     que o próprio ruff propõe.
  2. Com um LLM grátis (opcional): para falhas de teste e problemas de lint
     sem correção automática, pede a explicação e a correção ao LLM.

Escolha do LLM (variáveis de ambiente, a primeira que estiver disponível):
  Ollama local (100% grátis e offline)  http://localhost:11434
  GROQ_API_KEY                           plano grátis do Groq
  GEMINI_API_KEY                         plano grátis do Google AI Studio
  OPENROUTER_API_KEY                     modelos ":free" do OpenRouter
  QA_LLM=nenhum                          força o modo sem IA
  QA_MODELO=<nome>                       troca o modelo padrão do provedor
  QA_MAX_LLM=<n>                         máximo de chamadas ao LLM (padrão 25)

Atenção: Groq, Gemini e OpenRouter recebem trechos do seu código. Para
repositórios privados, prefira o Ollama.

Uso:
    python relatorio.py <caminho-do-projeto>
"""
import difflib
import json
import os
import re
import sys
import urllib.error
import urllib.request

PROVEDORES = {
    "ollama": ("http://localhost:11434/v1/chat/completions", None, "qwen2.5-coder:7b"),
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", "llama-3.3-70b-versatile"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "GEMINI_API_KEY", "gemini-2.5-flash"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY", "qwen/qwen-2.5-coder-32b-instruct:free"),
}

ALTA = re.compile(r"^(F821|F811|F822|F823|F63|F7|E9|B\d|PLE|S\d)")
MEDIA = re.compile(r"^(F|E7|BLE|TRY|PL)")


def gravidade(regra):
    if ALTA.match(regra):
        return "alta"
    if MEDIA.match(regra):
        return "média"
    return "baixa"


# ---------------------------------------------------------------- LLM

def ollama_no_ar():
    try:
        urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2)
        return True
    except Exception:
        return False


def escolher_llm():
    forcado = os.environ.get("QA_LLM", "").lower()
    if forcado == "nenhum":
        return None
    ordem = [forcado] if forcado in PROVEDORES else ["ollama", "groq", "gemini", "openrouter"]
    for nome in ordem:
        url, var, modelo = PROVEDORES[nome]
        if nome == "ollama" and not ollama_no_ar():
            continue
        if var and not os.environ.get(var):
            continue
        return {"nome": nome, "url": url, "chave": os.environ.get(var) if var else None,
                "modelo": os.environ.get("QA_MODELO", modelo)}
    return None


def perguntar(llm, prompt):
    corpo = json.dumps({
        "model": llm["modelo"],
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content":
             "Você é um revisor de código Python. Responda em português, curto e "
             "objetivo. Não invente código que não aparece no contexto."},
            {"role": "user", "content": prompt},
        ],
    }).encode()
    req = urllib.request.Request(llm["url"], data=corpo, headers={
        "Content-Type": "application/json",
        **({"Authorization": f"Bearer {llm['chave']}"} if llm["chave"] else {}),
    })
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r)["choices"][0]["message"]["content"].strip()
    except urllib.error.HTTPError as e:
        return f"_(LLM indisponível: HTTP {e.code})_"
    except Exception as e:  # noqa: BLE001 - relatório não pode quebrar por causa do LLM
        return f"_(LLM indisponível: {e})_"


# ---------------------------------------------------------------- código

def ler_linhas(projeto, arquivo):
    caminho = arquivo if os.path.isabs(arquivo) else os.path.join(projeto, arquivo)
    try:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return None


def trecho(linhas, linha, raio=6):
    ini, fim = max(1, linha - raio), min(len(linhas), linha + raio)
    return "\n".join(f"{n:>4} | {linhas[n - 1]}" for n in range(ini, fim + 1))


def diff_do_ruff(linhas, fix):
    """Aplica as edições do ruff sobre as linhas afetadas e devolve um diff."""
    edits = sorted(fix.get("edits") or [], key=lambda e: (e["location"]["row"], e["location"]["column"]))
    if not edits or linhas is None:
        return None

    # Edições distantes (ex.: um import no topo + o uso na linha 133) viram
    # trechos separados, para o diff não mostrar o arquivo inteiro.
    grupos = []
    for e in edits:
        if grupos and e["location"]["row"] <= grupos[-1][-1]["end_location"]["row"] + 1:
            grupos[-1].append(e)
        else:
            grupos.append([e])

    saida = []
    for grupo in grupos:
        ini = grupo[0]["location"]["row"]
        fim = min(max(e["end_location"]["row"] for e in grupo), len(linhas))
        antes = linhas[ini - 1:fim]
        texto = "\n".join(antes)
        offs = [0]
        for ln in antes:
            offs.append(offs[-1] + len(ln) + 1)

        def pos(loc, ini=ini, fim=fim, offs=offs, texto=texto):
            r = min(loc["row"], fim + 1) - ini
            return offs[r] + loc["column"] - 1 if r < len(offs) - 1 else len(texto)

        for e in reversed(grupo):
            a, b = pos(e["location"]), pos(e["end_location"])
            texto = texto[:a] + e["content"] + texto[b:]
        depois = texto.split("\n") if texto else []
        corpo = [ln for ln in difflib.unified_diff(antes, depois, lineterm="", n=1)
                 if not ln.startswith(("---", "+++", "@@"))]
        if corpo:
            if len(grupos) > 1:
                saida.append(f"@@ linha {ini} @@")
            saida += [f"{ln[0]} {ln[1:]}" if ln[:1] in "+-" else f"  {ln[1:]}" for ln in corpo]
    return "\n".join(saida) or None


FRAME = re.compile(r"^\s*(?:File \")?([\w./\\:-]+\.py)(?:\", line |:)(\d+)", re.M)


def codigo_do_traceback(traceback, ler, max_arquivos=4):
    """Mostra a função inteira (ou ±15 linhas) de cada frame do traceback."""
    blocos, vistos = [], set()
    for arq, ln in FRAME.findall(traceback):
        ln = int(ln)
        if (arq, ln) in vistos or "site-packages" in arq or len(blocos) >= max_arquivos:
            continue
        vistos.add((arq, ln))
        linhas = ler(arq)
        if not linhas:
            continue
        # sobe até o "def" que contém a linha, para o LLM ver a função inteira
        ini = ln
        while ini > 1 and not linhas[ini - 1].lstrip().startswith(("def ", "async def ")) and ln - ini < 40:
            ini -= 1
        fim = min(len(linhas), ln + 15)
        blocos.append(f"--- {arq} ---\n" + "\n".join(
            f"{n:>4} | {linhas[n - 1]}" for n in range(ini, fim + 1)))
    return "\n\n".join(blocos) or "(não encontrado)"


def avisar_se_mexe_no_assert(resposta):
    """Modelos pequenos às vezes "corrigem" o teste trocando o valor esperado
    pelo resultado errado. Se o diff só mexe em linhas de assert, avisa."""
    menos = [ln for ln in resposta.splitlines() if re.match(r"^-(?!--)", ln)]
    mais = [ln for ln in resposta.splitlines() if re.match(r"^\+(?!\+\+)", ln)]
    if menos and mais and all("assert" in ln for ln in menos + mais):
        return ("> ⚠️ **Cuidado:** a IA sugeriu mudar o valor esperado do teste. Na maioria "
                "das vezes o teste está certo e o erro está no código da aplicação; "
                "veja a causa descrita abaixo antes de aceitar.\n\n" + resposta)
    return resposta


def funcoes_chamadas(projeto, texto, max_funcoes=4):
    """Acha no projeto o 'def' das funções chamadas no assert que falhou
    (ex.: 'where 5.0 = media([2, 4, 6])' -> código de media)."""
    nomes = []
    for n in re.findall(r"\b([A-Za-z_]\w*)\(", texto):
        if n not in nomes and n not in dir(__builtins__) and not n.startswith("test_") and n != "assert":
            nomes.append(n)
    blocos = []
    for raiz, dirs, arquivos in os.walk(projeto):
        dirs[:] = [d for d in dirs if d not in (".venv", "venv", ".qa", ".git", "node_modules", "__pycache__")]
        for a in arquivos:
            if not a.endswith(".py") or a.startswith("test_") or a == "conftest.py":
                continue
            caminho = os.path.join(raiz, a)
            linhas = ler_linhas(projeto, caminho) or []
            for i, ln in enumerate(linhas):
                m = re.match(r"\s*(?:async\s+)?def\s+(\w+)\(", ln)
                if m and m.group(1) in nomes and len(blocos) < max_funcoes:
                    ind = len(ln) - len(ln.lstrip())
                    fim = i + 1
                    while fim < len(linhas) and fim - i < 60 and (
                            not linhas[fim].strip() or len(linhas[fim]) - len(linhas[fim].lstrip()) > ind):
                        fim += 1
                    rel = os.path.relpath(caminho, projeto)
                    blocos.append(f"--- {rel} ---\n" + "\n".join(
                        f"{n:>4} | {linhas[n - 1]}" for n in range(i + 1, fim + 1)))
    return "\n\n".join(blocos)


# ---------------------------------------------------------------- relatório

def main():
    projeto = os.path.abspath(sys.argv[1])
    qa = os.path.join(projeto, ".qa")
    with open(os.path.join(qa, "resumo.json"), encoding="utf-8") as f:
        resumo = json.load(f)
    try:
        with open(os.path.join(qa, "lint.json"), encoding="utf-8") as f:
            lint_bruto = json.load(f)
    except (OSError, json.JSONDecodeError):
        lint_bruto = []

    llm = escolher_llm()
    orcamento = int(os.environ.get("QA_MAX_LLM", "25"))
    usados = 0
    cache = {}

    def ler(arq):
        if arq not in cache:
            cache[arq] = ler_linhas(projeto, arq)
        return cache[arq]

    L, T = resumo["lint"], resumo["testes"]
    nome = os.path.basename(projeto)
    out = [f"# Relatório de qualidade: {nome}",
           f"Gerado em {resumo['gerado_em']} · Python: `{resumo['python']}`",
           f"Análise: {'LLM ' + llm['nome'] + ' (' + llm['modelo'] + ')' if llm else 'sem IA (só ruff + pytest)'}",
           ""]

    # avisos
    for etapa, d, cmd in (("Lint", L, "pip install ruff"), ("Testes", T, "pip install pytest")):
        if d["status"] == "ausente":
            out.append(f"> ⚠️ **{etapa} não rodou:** {d['erro']}. Rode `{cmd}` no ambiente do projeto.\n")
        elif d["status"] == "erro":
            out.append(f"> ⚠️ **{etapa} deu erro ao rodar:**\n>\n> ```\n> " +
                       str(d.get("erro", ""))[-1500:].replace("\n", "\n> ") + "\n> ```\n")

    if T["status"] == "ok" and T["total"] == 0:
        out.append("> ℹ️ **Nenhum teste pytest encontrado.** O pytest procura arquivos `test_*.py` "
                   "ou `*_test.py` com funções `test_*`. Vale criar uma pasta `tests/`.\n")

    # resumo
    auto = sum(1 for i in lint_bruto if i.get("fix"))
    out += ["## Resumo", "| | Total |", "|---|---|"]
    if L["status"] == "ok":
        out.append(f"| Problemas de lint | {L['total']} ({auto} com correção automática via `ruff check --fix`) |")
    if T["status"] == "ok":
        out.append(f"| Testes | {T['passaram']} passaram · {T['falhas']} falharam · {T['erros']} erros · {T['pulados']} pulados |")
    altas = sum(1 for i in lint_bruto if gravidade(i["code"]) == "alta")
    falhas = T.get("detalhes", []) if T["status"] == "ok" else []
    out += ["", f"**Prioridade:** {len(falhas)} falha(s) de teste e {altas} problema(s) de lint de gravidade alta. "
            "Corrija os testes primeiro; depois rode `ruff check --fix` para resolver o que é automático.", ""]

    # testes
    if falhas:
        out.append("## Falhas de teste")
        for n, f in enumerate(falhas, 1):
            out += [f"### {n}. `{f['teste']}` ({f['tipo']})",
                    f"- **Mensagem:** `{f['mensagem'][:300]}`",
                    "", "<details><summary>Traceback</summary>", "", "```", f["traceback"][-2500:], "```", "</details>", ""]
            if llm and usados < orcamento:
                usados += 1
                out += ["**Análise e correção sugerida (LLM, confira antes de aplicar):**", "",
                        avisar_se_mexe_no_assert(perguntar(llm,
                                  "Um teste pytest falhou. O teste descreve o comportamento ESPERADO: "
                                  "suponha que o erro está no código da aplicação, e só culpe o teste se "
                                  "ele estiver claramente errado (explique por quê). Nunca mude o valor "
                                  "esperado do teste só para aceitar o resultado atual.\n"
                                  "Responda: (1) onde está o erro, arquivo:linha; (2) a causa em 1-2 "
                                  "frases; (3) a correção mínima como bloco ```diff com - e + usando as "
                                  "linhas reais do código abaixo, sem quebrar os outros casos.\n\n"
                                  f"Teste: {f['teste']}\nMensagem: {f['mensagem']}\n\n"
                                  f"Traceback:\n{f['traceback'][-3000:]}\n\n"
                                  f"Código dos arquivos do traceback:\n{codigo_do_traceback(f['traceback'], ler)}\n\n"
                                  "Funções da aplicação chamadas no teste:\n"
                                  f"{funcoes_chamadas(projeto, f['mensagem'] + chr(10) + f['traceback']) or '(nenhuma)'}")),
                        ""]

    # lint
    if lint_bruto:
        out.append("## Problemas de lint")
        ordem = {"alta": 0, "média": 1, "baixa": 2}
        itens = sorted(lint_bruto, key=lambda i: (ordem[gravidade(i["code"])],
                                                    os.path.relpath(i["filename"], projeto),
                                                    i["location"]["row"]))
        vistos = {}
        for i in itens:
            chave = (i["code"], os.path.relpath(i["filename"], projeto))
            vistos.setdefault(chave, []).append(i)
        for (regra, arq), grupo in vistos.items():
            i = grupo[0]
            linha = i["location"]["row"]
            g = gravidade(regra)
            out += [f"### `{arq}:{linha}` · `{regra}` · gravidade {g}",
                    f"- **Problema:** {i['message']}" + (f" ([regra]({i['url']}))" if i.get("url") else "")]
            if len(grupo) > 1:
                outras = sorted({x["location"]["row"] for x in grupo[1:]} - {linha})
                if outras:
                    out.append(f"- **Repete em:** linhas {', '.join(map(str, outras))}")
            linhas = ler(i["filename"])
            d = diff_do_ruff(linhas, i["fix"]) if i.get("fix") else None
            if d:
                out += [f"- **Correção sugerida** (ruff: {i['fix'].get('message') or 'automática'}):",
                        "```diff", d, "```"]
            elif llm and usados < orcamento and g != "baixa" and linhas:
                usados += 1
                out += ["- **Correção sugerida (LLM):**", "",
                        perguntar(llm,
                                  f"O ruff apontou `{regra}: {i['message']}` em {arq}, linha {linha}. "
                                  "Explique em 1 frase por que importa e mostre a correção mínima como "
                                  "bloco ```diff com - e + usando as linhas reais.\n\n" + trecho(linhas, linha))]
            elif linhas:
                out += ["- **Trecho:**", "```python", trecho(linhas, linha, 2), "```"]
            out.append("")

    if llm and usados >= orcamento:
        out.append(f"_Limite de {orcamento} chamadas ao LLM atingido; aumente com QA_MAX_LLM._")

    destino = os.path.join(qa, "RELATORIO.md")
    with open(destino, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"Relatório: {destino}  (LLM: {llm['nome'] if llm else 'nenhum'}, chamadas: {usados})")


if __name__ == "__main__":
    main()
