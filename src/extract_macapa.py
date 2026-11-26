import requests
from bs4 import BeautifulSoup
import json
from sys import argv
from datetime import datetime, timedelta

BASE = "https://macapa.ap.gov.br"
URL = f"{BASE}"+"/diarios-oficiais/"

def call(method, params=None, updates=None):
  """Faz o POST /livewire/update, como o navegador faz."""
  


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
  # Agora preciso fazer um post com data de busca com os target
  # wire:search

  currentDay = datetime.now()
  initialDate = currentDay - timedelta(days=n_days)

  currentDay = currentDay.strftime("%Y-%m-%d")
  initialDate = initialDate.strftime("%Y-%m-%d")

  payload = {
    "_token": token_session,
    "components": [
      {
        "calls": [
          {
            "path": "",
            "method": "search",
            "params": [],
          }
        ],
        "snapshot": snapshot,
        "updates": {"initialDate": initialDate, "finalDate": currentDay},
      }
    ]
  }

  response = req_session.post(
    update_url,
    json=payload,
    headers={
      "X-Livewire": "",
      "Content-Type": " /json",
      "Accept": "application/json",
      "Origin": BASE,
      "Referer": URL,
    },
    timeout=30,
  )
  response.raise_for_status()
  components = response.json()["components"][0]
  snapshot = components["snapshot"]
  total_pages = snapshot["totalPages"]
  content_per_page = snapshot["perPage"] 
  print(snapshot)

  # Preciso estruturar essa saida


if __name__ == "__main__":
  if len(argv) != 2:
    print("Uso: uv run src/extract_macapa.py days=N")
    exit(1)

  days = argv[1].split("=")[1]
  start(int(days))