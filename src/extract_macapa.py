import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from time import sleep

import requests
from bs4 import BeautifulSoup

BASE = "https://macapa.ap.gov.br"
URL = f"{BASE}"+"/diarios-oficiais/"
OUTPUT = Path("data/macapa_listagem.json")
DELAY_SECONDS = 1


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
  return response.json()["components"][0]["snapshot"]

def parse_results(snapshot: str) -> tuple[list[dict], dict]:
  """Extrai a lista de diários e os dados do snapshot Livewire."""
  data = json.loads(snapshot)["data"]
  # Formato Livewire: [[ [item, {"s":"arr"}], ... ], {"s":"arr"}]
  items = [entry[0] for entry in data["searchResults"][0]]
  return items, data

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
  req.raise_for_status() # Se ocorrer erro http lança o erro

  soup = BeautifulSoup(req.text, "html.parser")

  script = soup.find("script", attrs={"data-csrf": True})
  if not script:
    raise RuntimeError("Token CSRF do LiveWire não encontrado na página.")

  token_session = script['data-csrf']
  update_url = BASE + script.get("data-update-uri", "/livewire/update")

  for conteudo in soup.find_all(attrs={"wire:snapshot": True}):
    snapshot = conteudo["wire:snapshot"]

  # Página 1: dispara a busca com o intervalo de datas
  snapshot = livewire_call(
    req_session, update_url, token_session,
    snapshot, "search", [],
    {"initialDate": initial_date.isoformat(), "finalDate": final_date.isoformat()},
  )
  diarios, data = parse_results(snapshot)
  total_pages = data.get("totalPages", 1)

  # Páginas 2..N: reenvia o snapshot mais recente chamando setPage(n)
  for page in range(2, total_pages + 1):
    sleep(DELAY_SECONDS)  # intervalo entre requisições para não sobrecarregar a fonte
    snapshot = livewire_call(
      req_session, update_url, token_session,
      snapshot, "setPage", [page], {},
    )
    items, _ = parse_results(snapshot)
    diarios.extend(items)

  path = save_listing(diarios, initial_date, final_date, total_pages, collected_at)
  print(f"Total: {len(diarios)} diários em {total_pages} página(s) -> {path}")
  return diarios

if __name__ == "__main__":
  today = date.today()
  parser = argparse.ArgumentParser(description="Lista os diários oficiais de Macapá em um intervalo de datas.")
  parser.add_argument("--inicio", type=date.fromisoformat, default=today - timedelta(days=59),
                      help="Data inicial no formato AAAA-MM-DD (padrão: hoje - 59 dias)")
  parser.add_argument("--fim", type=date.fromisoformat, default=today,
                      help="Data final no formato AAAA-MM-DD (padrão: hoje)")
  args = parser.parse_args()

  if args.inicio > args.fim:
    parser.error("--inicio deve ser anterior ou igual a --fim")

  start(args.inicio, args.fim)
