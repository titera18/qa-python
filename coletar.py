"""
Coleta de qualidade para projetos Python (etapas sem IA).

Roda o ruff (lint) e o pytest (testes) no projeto indicado e grava em
<projeto>/.qa/:
    lint.json     saída bruta do ruff
    pytest.xml    saída JUnit do pytest
    pytest.txt    saída de texto do pytest (tracebacks completos)
    resumo.json   resumo condensado, lido pelo agente relatorio-qualidade

Uso:
    python coletar.py <caminho-do-projeto> [--instalar]

--instalar  instala ruff e pytest no interpretador do projeto se faltarem.
--python    caminho de outro interpretador (ex.: uma venv fora do projeto).

O interpretador usado é o da .venv do projeto (se existir); senão, o
Python que está rodando este script.
"""
import argparse
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime


def achar_python(projeto):
    for rel in (r".venv\Scripts\python.exe", "venv/Scripts/python.exe",
                ".venv/bin/python", "venv/bin/python"):
        p = os.path.join(projeto, rel)
        if os.path.exists(p):
            return p
    return sys.executable


def tem_modulo(python, modulo):
    r = subprocess.run([python, "-c", f"import {modulo}"], capture_output=True)
    return r.returncode == 0


def rodar(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def coletar_lint(python, projeto, saida):
    if not tem_modulo(python, "ruff"):
        return {"status": "ausente", "erro": "ruff não instalado (use --instalar)"}
    r = rodar([python, "-m", "ruff", "check", ".", "--output-format", "json",
               "--exclude", ".qa,.venv,venv"], projeto)
    with open(os.path.join(saida, "lint.json"), "w", encoding="utf-8") as f:
        f.write(r.stdout or "[]")
    try:
        itens = json.loads(r.stdout or "[]")
    except json.JSONDecodeError:
        return {"status": "erro", "erro": r.stderr.strip()[:2000]}
    problemas = []
    for it in itens:
        problemas.append({
            "arquivo": os.path.relpath(it["filename"], projeto),
            "linha": it["location"]["row"],
            "coluna": it["location"]["column"],
            "regra": it["code"],
            "mensagem": it["message"],
            "url": it.get("url"),
            "correcao_automatica": bool(it.get("fix")),
        })
    return {"status": "ok", "total": len(problemas), "problemas": problemas}


def coletar_testes(python, projeto, saida):
    if not tem_modulo(python, "pytest"):
        return {"status": "ausente", "erro": "pytest não instalado (use --instalar)"}
    xml = os.path.join(saida, "pytest.xml")
    r = rodar([python, "-m", "pytest", "-q", "-rA", "--tb=short",
               f"--junitxml={xml}", "-p", "no:cacheprovider"], projeto)
    with open(os.path.join(saida, "pytest.txt"), "w", encoding="utf-8") as f:
        f.write(r.stdout + "\n" + r.stderr)
    if not os.path.exists(xml):
        return {"status": "erro", "codigo_saida": r.returncode,
                "erro": (r.stdout + r.stderr)[-4000:]}
    raiz = ET.parse(xml).getroot()
    suites = [raiz] if raiz.tag == "testsuite" else list(raiz)
    cont = {"total": 0, "falhas": 0, "erros": 0, "pulados": 0}
    falhas = []
    for s in suites:
        cont["total"] += int(s.get("tests", 0))
        cont["falhas"] += int(s.get("failures", 0))
        cont["erros"] += int(s.get("errors", 0))
        cont["pulados"] += int(s.get("skipped", 0))
        for caso in s.iter("testcase"):
            for tipo in ("failure", "error"):
                el = caso.find(tipo)
                if el is not None:
                    falhas.append({
                        "teste": f'{caso.get("classname")}::{caso.get("name")}',
                        "arquivo": caso.get("file"),
                        "linha": caso.get("line"),
                        "tipo": "falha" if tipo == "failure" else "erro",
                        "mensagem": (el.get("message") or "")[:500],
                        "traceback": (el.text or "")[-3000:],
                    })
    cont["passaram"] = cont["total"] - cont["falhas"] - cont["erros"] - cont["pulados"]
    return {"status": "ok", "codigo_saida": r.returncode, **cont, "detalhes": falhas}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("projeto")
    ap.add_argument("--instalar", action="store_true")
    ap.add_argument("--python", help="interpretador a usar (padrão: .venv do projeto)")
    a = ap.parse_args()

    projeto = os.path.abspath(a.projeto)
    saida = os.path.join(projeto, ".qa")
    os.makedirs(saida, exist_ok=True)
    python = a.python or achar_python(projeto)

    if a.instalar:
        faltando = [m for m in ("ruff", "pytest") if not tem_modulo(python, m)]
        if faltando:
            subprocess.run([python, "-m", "pip", "install", "-q", *faltando], check=True)

    resumo = {
        "projeto": projeto,
        "python": python,
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "lint": coletar_lint(python, projeto, saida),
        "testes": coletar_testes(python, projeto, saida),
    }
    with open(os.path.join(saida, "resumo.json"), "w", encoding="utf-8") as f:
        json.dump(resumo, f, ensure_ascii=False, indent=2)

    l, t = resumo["lint"], resumo["testes"]
    print(f"Resumo gravado em {os.path.join(saida, 'resumo.json')}")
    print(f"  lint:   {l.get('total', l['status'])} problema(s)" if l["status"] == "ok" else f"  lint:   {l['status']} - {l.get('erro')}")
    if t["status"] == "ok":
        print(f"  testes: {t['passaram']} ok, {t['falhas']} falha(s), {t['erros']} erro(s), {t['pulados']} pulado(s)")
    else:
        print(f"  testes: {t['status']} - {str(t.get('erro'))[:300]}")


if __name__ == "__main__":
    main()
