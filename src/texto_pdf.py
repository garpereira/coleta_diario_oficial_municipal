"""Extração de texto de PDF, página a página, com os dados que a verificação usa
para provar que o texto saiu completo.

Texto nativo (pymupdf) sempre; OCR (rapidocr + OpenVINO) só na área das imagens
das páginas em que a imagem provavelmente contém texto."""
import re
from functools import cache

import numpy as np
import pymupdf
from rapidocr import EngineType, LangRec, ModelType, OCRVersion, RapidOCR

# Fração da área da página coberta por imagens a partir da qual a imagem
# provavelmente contém texto. Ex.: a p. 36 da edição 18422 de Fortaleza é um
# balancete contábil colado como imagem (60% da página, 89 caracteres de texto).
# Logos e brasões das outras páginas ficam abaixo de 10%.
LIMITE_AREA_IMAGEM = 0.30
# Abaixo disso a página é considerada sem texto (cabeçalho sozinho já passa de 50).
MIN_CARACTERES = 50
OCR_DPI = 200


@cache
def motor_ocr() -> RapidOCR:
  """Carrega o OCR uma vez só. Rec LATIN (tem acentos do português); OpenVINO
  é ~10x mais rápido que onnxruntime na CPU com o mesmo texto."""
  openvino = EngineType.OPENVINO
  return RapidOCR(params={
    "Global.use_cls": False,
    "Det.engine_type": openvino,
    "Cls.engine_type": openvino,
    "Rec.engine_type": openvino,
    "Rec.lang_type": LangRec.LATIN,
    "Rec.ocr_version": OCRVersion.PPOCRV5,
    "Rec.model_type": ModelType.MOBILE,
  })


def area_imagens(page: pymupdf.Page) -> float:
  """Fração da página coberta por imagens."""
  total = 0.0
  for info in page.get_image_info():
    r = pymupdf.Rect(info["bbox"]) & page.rect
    total += r.width * r.height
  return total / (page.rect.width * page.rect.height)


def junta_linhas(boxes, txts) -> str:
  """Agrupa as caixas do OCR em linhas (mesma altura) e ordena cada linha da
  esquerda para a direita, para que uma linha de tabela continue numa linha só."""
  linhas = []  # [y_centro, altura, [(x, texto), ...]]
  for box, txt in sorted(zip(boxes, txts), key=lambda b: b[0][:, 1].mean()):
    y, altura = box[:, 1].mean(), box[:, 1].max() - box[:, 1].min()
    if linhas and abs(y - linhas[-1][0]) < altura / 2:
      linhas[-1][2].append((box[:, 0].min(), txt))
    else:
      linhas.append([y, altura, [(box[:, 0].min(), txt)]])
  return "\n".join(" ".join(t for _, t in sorted(partes)) for _, _, partes in linhas)


def ocr_imagens(page: pymupdf.Page) -> tuple[str, list[float]]:
  """OCR da área que contém todas as imagens da página."""
  area = pymupdf.Rect()
  for info in page.get_image_info():
    area |= pymupdf.Rect(info["bbox"])
  return ocr_regiao(page, area)


def ocr_regiao(page: pymupdf.Page, area: pymupdf.Rect) -> tuple[str, list[float]]:
  """OCR de uma região da página. Devolve o texto e a confiança de cada trecho."""
  pix = page.get_pixmap(dpi=OCR_DPI, clip=area & page.rect, colorspace=pymupdf.csRGB, alpha=False)
  img = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, 3)
  resultado = motor_ocr()(img)
  if not resultado.txts:
    return "", []
  return junta_linhas(resultado.boxes, resultado.txts), list(resultado.scores)


def extrai_texto(pdf_path: str) -> dict:
  """Extrai o texto do PDF. Páginas separadas por \\f.

  Devolve também, para a verificação:
  - paginas: total de páginas do PDF
  - paginas_sem_texto: páginas que terminaram com menos de MIN_CARACTERES
  - paginas_ocr: páginas com imagem grande, em que o OCR foi aplicado
  - ocr_confianca: confiança média do OCR (None se não houve OCR)
  """
  paginas, paginas_ocr, confiancas = [], [], []
  with pymupdf.open(pdf_path) as doc:
    for page in doc:
      texto = page.get_text()
      if area_imagens(page) >= LIMITE_AREA_IMAGEM:
        texto_ocr, scores = ocr_imagens(page)
        texto = f"{texto}\n{texto_ocr}"
        paginas_ocr.append(page.number + 1)
        confiancas.extend(scores)
      paginas.append(texto)
  sem_texto = [i + 1 for i, t in enumerate(paginas) if len(re.sub(r"\s", "", t)) < MIN_CARACTERES]
  return {
    "texto": "\f".join(paginas),
    "paginas": len(paginas),
    "paginas_sem_texto": sem_texto,
    "paginas_ocr": paginas_ocr,
    "ocr_confianca": round(sum(confiancas) / len(confiancas), 3) if confiancas else None,
  }
