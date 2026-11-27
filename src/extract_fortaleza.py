import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from time import sleep
from urllib.parse import urlencode

import requests

BASE = "https://diariooficial.fortaleza.ce.gov.br"
URL = f"{BASE}/"
SEARCH_URL = f"{BASE}/api/search"
OUTPUT = Path("data/fortaleza_listagem.json")
# O site grava a hora da última busca no cookie de sessão e exige captcha
# se duas buscas chegarem com menos de ~5s de intervalo.
DELAY_SECONDS = 6
PAGE_SIZE = 200  # máximo aceito pela API (valores maiores são reduzidos para 200)


def search_page(req_session: requests.Session, year: int, page: int) -> dict:
  """Busca uma página de resultados da API para o ano informado."""
  payload = {
    "ano": str(year),
    "captcha": "",
    "conteudo": None,
    "mes": "",
    "nrDom": None,
    "page": page,
    "pageSize": PAGE_SIZE,
  }
  response = req_session.post(
    SEARCH_URL,
    json=payload,
    headers={
      "Accept": "application/json",
      "Origin": BASE,
      "Referer": URL,
      "Content-Type": "application/json",
    },
    timeout=60,
  )
  if response.status_code == 400 and response.json().get("requiresCaptcha"):
    raise RuntimeError(
      f"A fonte exigiu captcha (ano {year}, página {page}). "
      "Aumente DELAY_SECONDS e tente novamente."
    )
  response.raise_for_status()
  return response.json()["list"]


def pdf_url(entry: dict) -> str:
  """Monta o link do PDF da edição a partir do id e do nome do arquivo.
  Exemplo: https://diariooficial.fortaleza.ce.gov.br/api/nodes/2ee97a46-8fab-4bba-a97a-468fab9bba04/content?inline=1&name=26112026%20-%2018445.pdf
  """
  query = f"inline=1&name={entry['name'].replace(" ","%20")}"
  return f"{BASE}/api/nodes/{entry['id']}/content?{query}"


def fetch_year(req_session: requests.Session, year: int) -> tuple[list[dict], int]:
  """Percorre todas as páginas de um ano e devolve as entries e o nº de páginas."""
  entries = []
  page = 1
  while True:
    result = search_page(req_session, year, page)
    for item in result["entries"]:
      entry = item["entry"]
      entry["link"] = pdf_url(entry)
      entries.append(entry)
    if not result["pagination"]["hasMoreItems"]:
      return entries, page
    page += 1
    sleep(DELAY_SECONDS)  # intervalo entre requisições para não sobrecarregar a fonte

def publication_date(entry: dict) -> date:
  # Formato da API: "2026-11-26T00:00:00"
  return date.fromisoformat(entry["dataPublicacao"][:10])


def save_listing(diarios: list[dict], initial_date: date, final_date: date, total_pages: int, collected_at: str) -> Path:
  """Salva a listagem crua da fonte para ser usada pela extração e verificação."""
  OUTPUT.parent.mkdir(parents=True, exist_ok=True)
  listing = {
    "fonte": URL,
    "data_inicial": initial_date.isoformat(),
    "data_final": final_date.isoformat(),
    "coletado_em": collected_at,
    "total_paginas": total_pages,
    "total_edicoes": len(diarios),
    "edicoes": diarios,
  }
  OUTPUT.write_text(json.dumps(listing, ensure_ascii=False, indent=2), encoding="utf-8")
  return OUTPUT


def start(initial_date: date, final_date: date) -> list[dict]:
  collected_at = datetime.now().astimezone().isoformat(timespec="seconds")
  req_session = requests.Session()
  req = req_session.get(URL, timeout=30)
  req.raise_for_status()  # Se ocorrer erro http lança o erro

  # A API só filtra por ano: busca cada ano do intervalo e filtra pela data depois
  diarios = []
  total_pages = 0
  for year in range(initial_date.year, final_date.year + 1):
    entries, pages = fetch_year(req_session, year)
    total_pages += pages
    diarios.extend(e for e in entries if initial_date <= publication_date(e) <= final_date)
    sleep(DELAY_SECONDS)

  diarios.sort(key=publication_date)
  path = save_listing(diarios, initial_date, final_date, total_pages, collected_at)
  print(f"Total: {len(diarios)} diários em {total_pages} página(s) -> {path}")
  return diarios


if __name__ == "__main__":
  today = date.today()
  parser = argparse.ArgumentParser(description="Lista os diários oficiais de Fortaleza em um intervalo de datas.")
  parser.add_argument("--inicio", type=date.fromisoformat, default=today - timedelta(days=59),
                      help="Data inicial no formato AAAA-MM-DD (padrão: hoje - 59 dias)")
  parser.add_argument("--fim", type=date.fromisoformat, default=today,
                      help="Data final no formato AAAA-MM-DD (padrão: hoje)")
  args = parser.parse_args()

  if args.inicio > args.fim:
    parser.error("--inicio deve ser anterior ou igual a --fim")

  start(args.inicio, args.fim)
