import hashlib
import json
from datetime import date, datetime, timedelta
from pathlib import Path
import sys
from time import sleep
import logging
import re
import requests
import argparse

from texto_pdf import extrai_texto

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

BASE = "https://diariooficial.fortaleza.ce.gov.br"
URL = f"{BASE}/"
SEARCH_URL = f"{BASE}/api/search"
OUTPUT = Path("data/raw/fortaleza.json")
# O site grava a hora da última busca no cookie de sessão e exige captcha
# se duas buscas chegarem com menos de ~5s de intervalo.
DELAY_SECONDS = 6
PAGE_SIZE = 200  # máximo aceito pela API (valores maiores são reduzidos para 200)
DOWNLOAD = False  # se True, baixa os PDFs; se False, apenas gera a listagem


def monta_link_pdf(entry: dict) -> str:
  """Monta o link do PDF da edição a partir do id e do nome do arquivo.
  Exemplo: https://diariooficial.fortaleza.ce.gov.br/api/nodes/2ee97a46-8fab-4bba-a97a-468fab9bba04/content?inline=1&name=26112026%20-%2018445.pdf
  """
  query = f"inline=1&name={entry['name'].replace(" ","%20")}"
  return f"{BASE}/api/nodes/{entry['id']}/content?{query}"

def baixa_pdfs(entries: list[dict], req_session: requests.Session) -> list[dict]:
  """Baixa os PDFs das edições listadas e registra caminho, hash e data da coleta.

  Reaproveita o PDF já baixado se o tamanho bater com o informado pela API.
  Se não bater, baixa de novo: a fonte às vezes substitui o arquivo de uma
  edição já publicada (ex.: a 18445 passou de 2708836 para 3176047 bytes).
  """
  logging.info(f"Baixando PDFs das edições listadas ({len(entries)} arquivos)...")
  for entry in entries:
    pdf_path = Path("data/pdf") / "fortaleza" / entry["name"]
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_path.exists() and pdf_path.stat().st_size == entry["sizeInBytes"]:
      logging.info(f"PDF já existe: {pdf_path}")
      # coleta = quando o arquivo foi baixado
      coletado_em = datetime.fromtimestamp(pdf_path.stat().st_mtime).astimezone()
    else:
      logging.info(f"Baixando PDF: {entry['link']} -> {pdf_path}")
      response = req_session.get(entry["link"], timeout=60)
      response.raise_for_status()
      pdf_path.write_bytes(response.content)
      coletado_em = datetime.now().astimezone()
      sleep(DELAY_SECONDS)
    entry["local_path"] = str(pdf_path)
    entry["sha256"] = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    entry["coletado_em"] = coletado_em.isoformat(timespec="seconds")
  return entries

def busca_dados_paginado(req_session: requests.Session, year:int, page: int) -> dict:
  """Busca uma página de resultados da API para o ano informado."""
  payload = {
    "ano": year,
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
    logging.error(f"A fonte exigiu captcha (página {page}). Aumente DELAY_SECONDS e tente novamente.")
    sys.exit(1)
  response.raise_for_status()
  return response.json()["list"]

def buscar_dados(req_session: requests.Session, year: int) -> tuple[list[dict], int]:
  """Percorre todas as páginas da API e devolve as entries e o nº de páginas."""
  entries = []
  page = 1
  while True:
    result = busca_dados_paginado(req_session, year, page)
    for item in result["entries"]:
      entry = item["entry"]
      entry["link"] = monta_link_pdf(entry)
      entries.append(entry)
    if not result["pagination"]["hasMoreItems"]:
      return entries, page
    page += 1
    sleep(DELAY_SECONDS)  # intervalo entre requisições para não sobrecarregar a fonte

def publication_date(entry: dict) -> date:
  # Formato da API: "2026-11-26T00:00:00"
  return date.fromisoformat(entry["dataPublicacao"][:10])


# Tipo de edicao é necessario verificar se há alguma informação dentro dos dados extraidos
# Se não houver qualquer informação, checar pelas características do que é um arquivo
# Fontes:
## https://glossario.noticiasgamadf.com.br/glossario/o-que-e-diario-oficial/
## https://e-dou.com.br/guia-diario-oficial-da-uniao/
#  exemplo de  suplemento
# "entry": {
#   "id": "7de99935-9df3-4654-a999-359df38654a2",
#   "name": "Suplemento - 17102025 - 18175.pdf", acusa aqui que é um suplemento
#   "modifiedAt": "2026-04-13T18:55:06.465+0000",
#   "sizeInBytes": 171846,
#   "content": {
#       "sizeInBytes": 171846
#   },
#   "isFile": true,
#   "isFolder": false,
#   "nrDiarioOficial": "18175s", e tambem aqui
#   "dataPublicacao": "2025-10-17T00:00:00",
#   "tituloDescricao": "None"
# }

def tipo_edicao(entry: dict) -> str:
  """Tipo da edição a partir do nome do arquivo, do número e do cabeçalho do PDF.

  Suplemento: a fonte marca no nome ("Suplemento - 17102025 - 18175.pdf") e no
  número ("18175s"). Extra: nenhum caso encontrado).
  """
  if "suplemento" in entry["name"].lower() or "s" in entry["nrDiarioOficial"].lower():
    return "suplemento"
  return "normal"

def filtrar_por_data(entries: list[dict], initial_date: date, final_date: date) -> list[dict]:
  """Filtra a lista de entries para o intervalo de datas informado."""
  return [e for e in entries if initial_date <= publication_date(e) <= final_date]

def remover_duplicatas(entries: list[dict]) -> list[dict]:
  """A fonte às vezes publica o mesmo PDF duas vezes com outro nome
  (ex.: "10112026 - 18434-t.pdf" e "16112026 - 18438 (1).pdf", ambos byte a byte
  iguais ao original). Considera duplicata: mesmo número, mesma data e mesmo
  conteúdo (sha256; sem o PDF baixado, usa o tamanho como aproximação).
  Mantém o nome mais curto (o nome padrão "DDMMAAAA - NNNNN.pdf")."""
  unicas = {}
  for entry in sorted(entries, key=lambda e: len(e["name"])):
    conteudo = entry.get("sha256") or entry["sizeInBytes"]
    chave = (entry["nrDiarioOficial"], entry["dataPublicacao"], conteudo)
    unicas.setdefault(chave, entry)
  return sorted(unicas.values(), key=publication_date)

def padroniza_entry(entry: dict) -> dict:
  """Converte uma entry da API para o formato padrão de saída."""
  return {
    "fonte": "fortaleza",
    "data_publicacao": publication_date(entry).isoformat(),
    "numero_edicao": entry["nrDiarioOficial"],
    "tipo": entry["tipo"],
    "url": entry["link"],
    "texto": entry["texto"],
    "coletado_em": entry.get("coletado_em") if entry.get("coletado_em") else None,
  }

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

def extracao_fortaleza(initial_date: date, final_date: date, download: bool) -> None:
  collected_at = datetime.now().astimezone().isoformat(timespec="seconds")
  req_session = requests.Session()

  # A API permite buscar sem um intervalo definido de datas
  listaDiarios = []
  total_pages = 0
  for year in range(initial_date.year, final_date.year + 1):
    entries, pages = buscar_dados(req_session, year)
    total_pages += pages
    listaDiarios.extend(filtrar_por_data(entries, initial_date, final_date))

  # Com download, baixa tudo antes e remove duplicatas pelo hash do conteúdo.
  if download:
    listaDiarios = baixa_pdfs(listaDiarios, req_session)
  listaDiarios = remover_duplicatas(listaDiarios)

  if download:
    for entry in listaDiarios:
      logging.info(f"Extraindo texto: {entry['local_path']}")
      entry.update(extrai_texto(entry["local_path"]))
      entry["tipo"] = tipo_edicao(entry)
  
  path = save_listing(listaDiarios, initial_date, final_date, total_pages, collected_at)
  print(f"Total: {len(listaDiarios)} diários em {total_pages} página(s) -> {path}")

if __name__ == "__main__":
  logging.info("Executando extração de listagem do Diário Oficial de Fortaleza...\n")
  hoje = date.today()
  parser = argparse.ArgumentParser(description="Extrai listagem do Diário Oficial de Fortaleza.")
  parser.add_argument("data_inicial", nargs="?", type=date.fromisoformat, default=hoje - timedelta(days=59),
                      help="AAAA-MM-DD (padrão: 59 dias antes de hoje, totalizando 60 dias)")
  parser.add_argument("data_final", nargs="?", type=date.fromisoformat, default=hoje,
                      help="AAAA-MM-DD (padrão: hoje)")
  parser.add_argument("--download", action="store_true", help="Baixa os PDFs além de gerar a listagem.")
  args = parser.parse_args()
  if args.data_inicial > args.data_final:
    parser.error("data_inicial deve ser anterior ou igual a data_final")
  logging.info(f"Intervalo: {args.data_inicial} a {args.data_final}")
  if args.download:
    logging.info("Download de PDFs ativado.")
  extracao_fortaleza(args.data_inicial, args.data_final, args.download)
