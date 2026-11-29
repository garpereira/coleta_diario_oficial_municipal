import argparse
import hashlib
import json
import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from time import sleep

import pymupdf
import requests
from bs4 import BeautifulSoup

from texto_pdf import extrai_texto

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

BASE = "https://macapa.ap.gov.br"
URL = f"{BASE}/diarios-oficiais/"
OUTPUT = Path("data/raw/macapa.json")
OUTPUT_JSONL = Path("data/macapa.jsonl")
PDF_DIR = Path("data/pdf/macapa")
DELAY_SECONDS = 2
# Título no formato "DIÁRIO OFICIAL Nº: 5422-26/11/2026" ou "...Nº: 5234-A-12/02/2026"
TITULO = re.compile(r"Nº:\s*(\d+)((?:-[A-Z])*)-(\d{2}/\d{2}/\d{4})")


def livewire_call(
  req_session: requests.Session,
  update_url: str,
  token_session: str,
  snapshot: str,
  method: str,
  params: list,
  updates: dict,
) -> str:
  """Chama um método do componente Livewire e devolve o novo snapshot."""
  payload = {
    "_token": token_session,
    "components": [
      {
        "calls": [{"path": "", "method": method, "params": params}],
        "snapshot": snapshot,
        "updates": updates,
      }
    ],
  }
  response = req_session.post(
    update_url,
    json=payload,
    headers={
      "X-Livewire": "",
      "Content-Type": "application/json",
      "Accept": "application/json",
      "Origin": BASE,
      "Referer": URL,
    },
    timeout=30,
  )
  response.raise_for_status()
  sleep(DELAY_SECONDS)  # intervalo entre requisições para não sobrecarregar a fonte
  return response.json()["components"][0]["snapshot"]

def parse_results(snapshot: str) -> tuple[list[dict], dict]:
  """Extrai a lista de diários e os dados do snapshot Livewire."""
  data = json.loads(snapshot)["data"]
  # Formato Livewire: [[ [item, {"s":"arr"}], ... ], {"s":"arr"}]
  items = [entry[0] for entry in data["searchResults"][0]]
  return items, data

def abre_sessao() -> tuple[requests.Session, str, str, str]:
  """Abre a página e pega o token CSRF, a URL de update e o snapshot inicial."""
  req_session = requests.Session()
  req = req_session.get(URL, timeout=30)
  req.raise_for_status()
  soup = BeautifulSoup(req.text, "html.parser")
  script = soup.find("script", attrs={"data-csrf": True})
  if not script:
    raise RuntimeError("Token CSRF do Livewire não encontrado na página.")
  snapshots = [c["wire:snapshot"] for c in soup.find_all(attrs={"wire:snapshot": True})
               if '"official-diaries"' in c["wire:snapshot"]]
  if not snapshots:
    raise RuntimeError("Componente official-diaries não encontrado na página.")
  update_url = BASE + script.get("data-update-uri", "/livewire/update")
  return req_session, update_url, script["data-csrf"], snapshots[0]

def busca(sessao, update_url, token, snapshot, initial_date: date, final_date: date) -> tuple[list[dict], int]:
  """Busca por intervalo de datas (botão "Pesquisar"), página por página."""
  snapshot = livewire_call(
    sessao, update_url, token, snapshot, "search", [],
    {"initialDate": initial_date.isoformat(), "finalDate": final_date.isoformat()},
  )
  diarios, data = parse_results(snapshot)
  total_pages = data.get("totalPages", 1)
  for page in range(2, total_pages + 1):
    snapshot = livewire_call(sessao, update_url, token, snapshot, "setPage", [page], {})
    items, _ = parse_results(snapshot)
    diarios.extend(items)
  return diarios, total_pages

def data_item(item: dict) -> date:
  # Formato da fonte: "26/11/2026"
  return datetime.strptime(item["date"], "%d/%m/%Y").date()

def numero_edicao(item: dict) -> str:
  """Número tirado do título. O campo "id" não serve: a edição "5234-A" tem o
  mesmo id ("5234") da edição normal do dia."""
  return TITULO.search(item["title"]).group(2)

def tipo_edicao(item: dict) -> str:
  """A fonte só tem edições numeradas ("5422") e edições "-A" ("5234-A"): uma
  segunda edição com o mesmo número, no mesmo dia, em arquivo separado e menor.
  O cabeçalho não traz rótulo; pela definição, é um suplemento."""
  return "suplemento" if "-A" in numero_edicao(item) else "normal"

def pdf_valido(path: Path) -> bool:
  try:
    with pymupdf.open(path) as doc:
      return doc.page_count > 0
  except Exception:
    return False

def baixa_pdfs(diarios: list[dict], sessao: requests.Session) -> list[dict]:
  """Baixa os PDFs (grava em .part e renomeia, para não sobrar arquivo truncado)."""
  PDF_DIR.mkdir(parents=True, exist_ok=True)
  for item in diarios:
    pdf_path = PDF_DIR / item["link"].rsplit("/", 1)[1]
    if pdf_path.exists() and pdf_valido(pdf_path):
      logging.info(f"PDF já existe: {pdf_path}")
      coletado_em = datetime.fromtimestamp(pdf_path.stat().st_mtime).astimezone()
    else:
      logging.info(f"Baixando PDF: {item['link']}")
      response = sessao.get(item["link"], timeout=300)
      response.raise_for_status()
      parcial = pdf_path.with_suffix(".part")
      parcial.write_bytes(response.content)
      parcial.replace(pdf_path)
      coletado_em = datetime.now().astimezone()
      sleep(DELAY_SECONDS)
    item["local_path"] = str(pdf_path)
    item["sha256"] = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    item["coletado_em"] = coletado_em.isoformat(timespec="seconds")
  return diarios

def remover_duplicatas(diarios: list[dict]) -> list[dict]:
  """Mesmo número, mesma data e mesmo conteúdo (sha256, ou link sem o PDF)."""
  unicas = {}
  for item in diarios:
    chave = (numero_edicao(item), item["date"], item.get("sha256") or item["link"])
    unicas.setdefault(chave, item)
  return sorted(unicas.values(), key=lambda i: (data_item(i), numero_edicao(i)))

def padroniza_item(item: dict) -> dict:
  return {
    "fonte": "macapa",
    "data_publicacao": data_item(item).isoformat(),
    "numero_edicao": numero_edicao(item),
    "tipo": tipo_edicao(item),
    "url": item["link"],
    "texto": item["texto"],
    "coletado_em": item["coletado_em"],
    # usados pela verificação
    "arquivo": item["link"].rsplit("/", 1)[1],
    "sha256": item["sha256"],
    "paginas": item["paginas"],
    "paginas_sem_texto": item["paginas_sem_texto"],
    "paginas_ocr": item["paginas_ocr"],
    "ocr_confianca": item["ocr_confianca"],
    "paginas_baixa_confianca": item["paginas_baixa_confianca"],
    "paginas_paisagem": item["paginas_paisagem"],
  }

def salva_jsonl(diarios: list[dict]) -> Path:
  OUTPUT_JSONL.parent.mkdir(parents=True, exist_ok=True)
  with OUTPUT_JSONL.open("w", encoding="utf-8") as f:
    for item in diarios:
      f.write(json.dumps(padroniza_item(item), ensure_ascii=False) + "\n")
  return OUTPUT_JSONL

def save_listing(diarios: list[dict], initial_date: date, final_date: date, total_pages: int,
                 collected_at: str) -> Path:
  """Salva a listagem crua da fonte (sem o texto, que vai para o JSONL)."""
  OUTPUT.parent.mkdir(parents=True, exist_ok=True)
  listing = {
    "fonte": URL,
    "data_inicial": initial_date.isoformat(),
    "data_final": final_date.isoformat(),
    "coletado_em": collected_at,
    "total_paginas": total_pages,
    "total_edicoes": len(diarios),
    "edicoes": [{k: v for k, v in d.items() if k != "texto"} for d in diarios],
  }
  OUTPUT.write_text(json.dumps(listing, ensure_ascii=False, indent=2), encoding="utf-8")
  return OUTPUT

def extracao_macapa(initial_date: date, final_date: date, download: bool) -> None:
  collected_at = datetime.now().astimezone().isoformat(timespec="seconds")
  sessao, update_url, token, snapshot = abre_sessao()

  # A busca do site exclui a data inicial (buscando de 01/10, a edição de 01/10
  # não vem). Busca com 1 dia de folga em cada ponta e filtra aqui.
  um_dia = timedelta(days=1)
  diarios, total_pages = busca(sessao, update_url, token, snapshot, initial_date - um_dia, final_date + um_dia)
  diarios = [d for d in diarios if initial_date <= data_item(d) <= final_date]

  if download:
    diarios = baixa_pdfs(diarios, sessao)
  diarios = remover_duplicatas(diarios)

  if download:
    for item in diarios:
      logging.info(f"Extraindo texto (OCR): {item['local_path']}")
      item.update(extrai_texto(item["local_path"], colunas=2))

  path = save_listing(diarios, initial_date, final_date, total_pages, collected_at)
  print(f"Total: {len(diarios)} diários em {total_pages} página(s) -> {path}")
  if download:
    print(f"Edições com texto -> {salva_jsonl(diarios)}")

if __name__ == "__main__":
  hoje = date.today()
  parser = argparse.ArgumentParser(description="Coleta os diários oficiais de Macapá em um intervalo de datas.")
  parser.add_argument("data_inicial", nargs="?", type=date.fromisoformat, default=hoje - timedelta(days=59),
                      help="AAAA-MM-DD (padrão: 59 dias antes de hoje, totalizando 60 dias)")
  parser.add_argument("data_final", nargs="?", type=date.fromisoformat, default=hoje,
                      help="AAAA-MM-DD (padrão: hoje)")
  parser.add_argument("--so-listagem", action="store_true",
                      help="Só gera a listagem, sem baixar os PDFs nem extrair o texto.")
  args = parser.parse_args()
  if args.data_inicial > args.data_final:
    parser.error("data_inicial deve ser anterior ou igual a data_final")
  logging.info(f"Intervalo: {args.data_inicial} a {args.data_final}")
  extracao_macapa(args.data_inicial, args.data_final, download=not args.so_listagem)
