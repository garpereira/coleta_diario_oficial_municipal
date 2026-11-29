"""Extração de texto de PDF, página a página, com os dados que a verificação usa
para provar que o texto saiu completo."""
import re

import pymupdf

# Fração da área da página coberta por imagens a partir da qual a imagem
# provavelmente contém texto. Ex.: a p. 36 da edição 18422 de Fortaleza é um
# balancete contábil colado como imagem (60% da página, 89 caracteres de texto).
# Logos e brasões das outras páginas ficam abaixo de 10%.
LIMITE_AREA_IMAGEM = 0.30
# Abaixo disso a página é considerada sem texto (cabeçalho sozinho já passa de 50).
MIN_CARACTERES = 50


def area_imagens(page: pymupdf.Page) -> float:
  """Fração da página coberta por imagens."""
  total = 0.0
  for info in page.get_image_info():
    r = pymupdf.Rect(info["bbox"]) & page.rect
    total += r.width * r.height
  return total / (page.rect.width * page.rect.height)


def extrai_texto(pdf_path: str) -> dict:
  """Extrai o texto da camada nativa do PDF. Páginas separadas por \\f.

  Devolve também, para a verificação:
  - paginas: total de páginas do PDF
  - paginas_sem_texto: páginas com menos de MIN_CARACTERES
  - paginas_imagem: páginas com imagem grande (conteúdo que só OCR recupera)
  """
  with pymupdf.open(pdf_path) as doc:
    paginas = [page.get_text() for page in doc]
    paginas_imagem = [page.number + 1 for page in doc if area_imagens(page) >= LIMITE_AREA_IMAGEM]
  sem_texto = [i + 1 for i, t in enumerate(paginas) if len(re.sub(r"\s", "", t)) < MIN_CARACTERES]
  return {
    "texto": "\f".join(paginas),
    "paginas": len(paginas),
    "paginas_sem_texto": sem_texto,
    "paginas_imagem": paginas_imagem,
  }
