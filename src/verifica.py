"""Verifica os dados coletados de uma fonte e termina com erro (exit 1) se achar problema.

Uso:
  python src/verifica.py fortaleza
  python src/verifica.py fortaleza --amostra-ocr 20   # confere 20 páginas por OCR (precisa dos PDFs)

Lê data/<fonte>.jsonl (edições com texto) e data/raw/<fonte>.json (listagem da fonte).
Responde: a coleta está completa? Há duplicatas? Algum texto saiu vazio ou ilegível?
"""
import argparse
import json
import random
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path

TIPOS = {"normal", "extra", "suplemento"}
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]
PALAVRAS_COMUNS = set("de do da dos das e o a os as que em no na para com por ao".split())

# Limites medidos na coleta de Fortaleza (38 edições, 2.139 páginas), com folga:
# pior edição teve 68% de letras e 16,5% de palavras comuns. Por página não
# serve: tabelas só de números ficam bem abaixo disso e são legítimas.
MIN_LETRAS = 0.50
MIN_PALAVRAS_COMUNS = 0.10
MIN_CONFIANCA_OCR = 0.85
MIN_COBERTURA_AMOSTRA = 0.85

# Problemas da própria fonte, conferidos à mão. Viram aviso em vez de erro,
# mas continuam aparecendo no relatório.
EXCECOES = {
  ("fortaleza", "18435", "cabecalho"):
    "o PDF da fonte saiu impresso como Nº 18.434 (mesmo número da edição de 10/11); "
    "a data 11/11 e o conteúdo conferem, e 18435 é o número que segue a sequência da API",
  ("macapa", "5390", "sem_texto"):
    "a p. 40 é um formulário em branco do edital (tabela vazia, só o cabeçalho tem texto), conferido na imagem",
  ("macapa", "5418", "ancora"):
    "nas p. 47 e 55 o cabeçalho do escaneamento está borrado (p. 47) ou é uma faixa cinza sem texto (p. 55); "
    "a tabela de conteúdo das duas páginas foi lida, conferido na imagem",
}

# Fontes que não informam o total de itens da busca (não há com o que comparar a paginação).
FONTES_SEM_TOTAL = {"macapa": "a fonte não informa o total de itens da busca"}

erros: list[str] = []
avisos: list[str] = []


def problema(fonte: str, numero: str, regra: str, msg: str) -> None:
  if (fonte, numero, regra) in EXCECOES:
    avisos.append(f"{msg} -> exceção conhecida: {EXCECOES[(fonte, numero, regra)]}")
  else:
    erros.append(msg)


def verifica_completude(fonte: str, registros: list[dict], listagem: dict) -> None:
  # 1. A paginação da API trouxe tudo o que a própria API diz ter?
  totais = listagem.get("totais_api")
  if not totais and fonte in FONTES_SEM_TOTAL:
    avisos.append(f"{FONTES_SEM_TOTAL[fonte]}: completude conferida só pela numeração e pelos dias úteis")
  elif not totais:
    erros.append("listagem sem totais_api: não há como provar que a paginação veio completa")
  for chave, t in (totais or {}).items():
    if t["informado"] != t["recebido"]:
      erros.append(f"{chave}: fonte informou {t['informado']} itens, recebidos {t['recebido']}")

  # 2. Tudo o que foi listado virou registro com texto, e nada fora do intervalo.
  if len(registros) != listagem["total_edicoes"]:
    erros.append(f"listagem tem {listagem['total_edicoes']} edições, JSONL tem {len(registros)}")
  inicio, fim = date.fromisoformat(listagem["data_inicial"]), date.fromisoformat(listagem["data_final"])
  for r in registros:
    if not inicio <= date.fromisoformat(r["data_publicacao"]) <= fim:
      erros.append(f"{r['numero_edicao']}: data {r['data_publicacao']} fora do intervalo {inicio} a {fim}")

  # 3. Numeração contínua (suplementos têm sufixo, ex.: "18175s", e ficam de fora).
  numeros = sorted(int(r["numero_edicao"]) for r in registros if r["numero_edicao"].isdigit())
  if numeros:
    faltando = sorted(set(range(numeros[0], numeros[-1] + 1)) - set(numeros))
    if faltando:
      erros.append(f"números de edição faltando na sequência: {faltando}")

  # 4. Dia útil sem edição: aviso (pode ser feriado ou ponto facultativo).
  datas = {date.fromisoformat(r["data_publicacao"]) for r in registros}
  dia, sem_edicao = inicio, []
  while dia <= fim:
    if dia.weekday() < 5 and dia not in datas:
      sem_edicao.append(dia.isoformat())
    dia += timedelta(days=1)
  if sem_edicao:
    avisos.append(f"dias úteis sem edição (conferir se são feriados): {sem_edicao}")


def verifica_duplicatas(registros: list[dict]) -> None:
  for nome, chave in [("número+tipo", lambda r: (r["numero_edicao"], r["tipo"])),
                      ("sha256 do PDF", lambda r: r["sha256"]),
                      ("url", lambda r: r["url"])]:
    repetidos = [k for k, n in Counter(map(chave, registros)).items() if n > 1]
    if repetidos:
      erros.append(f"duplicatas por {nome}: {repetidos}")


def verifica_texto(fonte: str, r: dict) -> None:
  n, texto = r["numero_edicao"], r["texto"]
  paginas = texto.split("\f")
  if not texto.strip():
    erros.append(f"{n}: texto vazio")
    return
  if len(paginas) != r["paginas"]:
    erros.append(f"{n}: PDF tem {r['paginas']} páginas, texto tem {len(paginas)}")
  if r["paginas_sem_texto"]:
    problema(fonte, n, "sem_texto", f"{n}: páginas sem texto {r['paginas_sem_texto']}")
  if r["ocr_confianca"] is not None and r["ocr_confianca"] < MIN_CONFIANCA_OCR:
    erros.append(f"{n}: confiança do OCR {r['ocr_confianca']} < {MIN_CONFIANCA_OCR}")
  # A média da edição esconde uma página ruim (ex.: página girada lida como lixo).
  if r["paginas_baixa_confianca"]:
    erros.append(f"{n}: páginas com OCR de baixa confiança {r['paginas_baixa_confianca']}")

  # Ilegível: caractere de substituição, glifo sem Unicode, UTF-8 lido como latin-1.
  lixo = texto.count("�") + len(re.findall(r"\(cid:\d+\)", texto)) + len(re.findall("Ã[§£©¡³ª­µº]", texto))
  if lixo:
    erros.append(f"{n}: {lixo} caracteres ilegíveis (�, (cid:N) ou Ã§)")
  sem_espaco = re.sub(r"\s", "", texto)
  letras = sum(c.isalpha() for c in sem_espaco) / len(sem_espaco)
  palavras = re.findall(r"\w+", texto.lower())
  comuns = sum(p in PALAVRAS_COMUNS for p in palavras) / len(palavras)
  if letras < MIN_LETRAS or comuns < MIN_PALAVRAS_COMUNS:
    erros.append(f"{n}: texto pouco legível (letras {letras:.0%}, palavras comuns {comuns:.0%})")

  # O cabeçalho da 1ª página confirma número e data dos metadados.
  # "18.407" -> "18407"; "5234 - A" -> "5234-A"
  cabecalho = re.sub(r"(\d)\.(\d)", r"\1\2", paginas[0][:400])
  cabecalho = re.sub(r"(\d)\s*-\s*([A-Z])\b", r"\1-\2", cabecalho)
  d = date.fromisoformat(r["data_publicacao"])
  if not re.search(rf"\b{re.escape(n)}\b", cabecalho):
    problema(fonte, n, "cabecalho", f"{n}: número da edição não aparece no cabeçalho do PDF")
  # O mês é comparado com tolerância: o OCR às vezes troca uma letra ("novemDro").
  datas = re.findall(rf"\b0?{d.day}\s*de\s*(\w+)\s*de\s*{d.year}", cabecalho, re.I)
  if not any(SequenceMatcher(None, m.lower(), MESES[d.month - 1]).ratio() >= 0.8 for m in datas):
    problema(fonte, n, "cabecalho", f"{n}: data {d} não aparece no cabeçalho do PDF")

  # A partir da 2ª página o cabeçalho traz o número da página ("PÁGINA 2" em
  # Fortaleza, "pág. 02" em Macapá): nenhuma faltou ou trocou de lugar.
  # Em páginas paisagem de Macapá o cabeçalho fica na vertical e não é lido.
  ancora = {"fortaleza": r"PÁGINA 0?{i}\b", "macapa": r"p[áa]g\W*0?{i}\b"}.get(fonte)
  if ancora:
    fora = [i for i, p in enumerate(paginas[1:], start=2)
            if i not in r["paginas_paisagem"] and not re.search(ancora.format(i=i), p[:300], re.I)]
    if fora:
      problema(fonte, n, "ancora", f"{n}: páginas sem o número de página esperado no cabeçalho: {fora}")


def verifica_metadados(r: dict) -> None:
  n = r["numero_edicao"]
  if r["tipo"] not in TIPOS:
    erros.append(f"{n}: tipo '{r['tipo']}' fora de {sorted(TIPOS)}")
  if not r["url"].startswith("https://"):
    erros.append(f"{n}: url inválida {r['url']}")
  try:
    if datetime.fromisoformat(r["coletado_em"]).tzinfo is None:
      erros.append(f"{n}: coletado_em sem fuso horário")
  except (TypeError, ValueError):
    erros.append(f"{n}: coletado_em inválido {r['coletado_em']!r}")


def verifica_amostra_ocr(fonte: str, registros: list[dict], quantidade: int) -> None:
  """Confere de forma independente se o texto nativo está completo: passa OCR na
  página inteira e mede quanto das palavras vistas pelo OCR está no texto extraído.
  Ferramentas diferentes (camada de texto x pixels) não erram do mesmo jeito."""
  import pymupdf
  from texto_pdf import ocr_regiao

  candidatas = [(r, i) for r in registros for i in range(1, r["paginas"] + 1) if i not in r["paginas_ocr"]]
  for r, i in random.Random(0).sample(candidatas, min(quantidade, len(candidatas))):
    pdf = Path("data/pdf") / fonte / r["arquivo"]
    if not pdf.exists():
      avisos.append(f"amostra OCR: {pdf} não encontrado, página pulada")
      continue
    with pymupdf.open(pdf) as doc:
      texto_ocr, _ = ocr_regiao(doc[i - 1], doc[i - 1].rect)
    vistas = set(re.findall(r"\w{4,}", texto_ocr.lower()))
    extraidas = set(re.findall(r"\w{4,}", r["texto"].split("\f")[i - 1].lower()))
    cobertura = len(vistas & extraidas) / len(vistas) if vistas else 1.0
    print(f"  amostra OCR {r['numero_edicao']} p.{i}: {cobertura:.0%} das palavras do OCR estão no texto")
    if cobertura < MIN_COBERTURA_AMOSTRA:
      erros.append(f"{r['numero_edicao']} p.{i}: só {cobertura:.0%} das palavras do OCR estão no texto extraído")


def main() -> None:
  parser = argparse.ArgumentParser(description="Verifica os dados coletados de uma fonte.")
  parser.add_argument("fonte", help="nome da fonte, ex.: fortaleza")
  parser.add_argument("--amostra-ocr", type=int, default=0, metavar="N",
                      help="confere N páginas sorteadas contra OCR (precisa dos PDFs em data/pdf)")
  args = parser.parse_args()

  registros = [json.loads(l) for l in Path(f"data/{args.fonte}.jsonl").read_text(encoding="utf-8").splitlines()]
  listagem = json.loads(Path(f"data/raw/{args.fonte}.json").read_text(encoding="utf-8"))
  print(f"{args.fonte}: {len(registros)} edições de {listagem['data_inicial']} a {listagem['data_final']}")

  verifica_completude(args.fonte, registros, listagem)
  verifica_duplicatas(registros)
  for r in registros:
    verifica_texto(args.fonte, r)
    verifica_metadados(r)
  if args.amostra_ocr:
    verifica_amostra_ocr(args.fonte, registros, args.amostra_ocr)

  for a in avisos:
    print(f"AVISO: {a}")
  for e in erros:
    print(f"ERRO: {e}")
  print(f"{len(erros)} erro(s), {len(avisos)} aviso(s)")
  sys.exit(1 if erros else 0)


if __name__ == "__main__":
  sys.stdout.reconfigure(encoding="utf-8")
  main()
