import requests
from bs4 import BeautifulSoup
import json
from sys import argv
from datetime import datetime, timedelta

BASE = "https://macapa.ap.gov.br"
URL = f"{BASE}"+"/diarios-oficiais/"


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

def start(n_days:int):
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

  currentDay = datetime.now()
  initialDate = currentDay - timedelta(days=n_days)

  currentDay = currentDay.strftime("%Y-%m-%d")
  initialDate = initialDate.strftime("%Y-%m-%d")

  # Página 1: dispara a busca com o intervalo de datas
  snapshot = livewire_call(
    req_session, update_url, token_session,
    snapshot, "search", [], {"initialDate": initialDate, "finalDate": currentDay},
  )
  diarios, data = parse_results(snapshot)
  total_pages = data.get("totalPages", 1)

  # Páginas 2..N: reenvia o snapshot mais recente chamando setPage(n)
  for page in range(2, total_pages + 1):
    snapshot = livewire_call(
      req_session, update_url, token_session,
      snapshot, "setPage", [page], {},
    )
    items, _ = parse_results(snapshot)
    diarios.extend(items)

  print(json.dumps(diarios, ensure_ascii=False, indent=2))
  print(f"Total: {len(diarios)} diários em {total_pages} página(s)")
  return diarios

if __name__ == "__main__":
  if len(argv) != 2:
    print("Uso: uv run src/extract_macapa.py days=N")
    exit(1)

  days = argv[1].split("=")[1]
  result = start(int(days))
