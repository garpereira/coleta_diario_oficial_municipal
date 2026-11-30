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
# Confiança média da página abaixo da qual a leitura provavelmente saiu na
# orientação errada (lixo ~0,6; leitura boa > 0,93 nas páginas medidas).
MIN_CONFIANCA_ORIENTACAO = 0.85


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


def junta_duas_colunas(boxes, txts, largura: float) -> str:
  """Ordem de leitura de página em duas colunas (Macapá).

  Caixas que cruzam o meio da página (cabeçalho, títulos) formam faixas de
  largura total, lidas como linhas normais. Entre duas faixas, lê-se a coluna
  esquerda inteira e depois a direita."""
  meio, folga = largura / 2, largura * 0.01
  itens = list(zip(boxes, txts))
  cruzam = sorted((b[:, 1].min(), b[:, 1].max()) for b, _ in itens
                  if b[:, 0].min() < meio - folga and b[:, 0].max() > meio + folga)
  faixas = []
  for y0, y1 in cruzam:
    if faixas and y0 <= faixas[-1][1]:
      faixas[-1][1] = max(faixas[-1][1], y1)
    else:
      faixas.append([y0, y1])

  blocos = {}  # (y de início do bloco, 0 = faixa | 1 = esquerda | 2 = direita) -> itens
  for box, txt in itens:
    y = box[:, 1].mean()
    faixa = next((f for f in faixas if f[0] <= y <= f[1]), None)
    if faixa:
      chave = (faixa[0], 0)
    else:
      inicio = max([f[1] for f in faixas if f[1] < y], default=-1)
      chave = (inicio, 1 if box[:, 0].max() <= meio + folga else 2)
    blocos.setdefault(chave, []).append((box, txt))
  return "\n".join(junta_linhas(*zip(*blocos[k])) for k in sorted(blocos))


def ocr_imagens(page: pymupdf.Page, colunas: int = 1) -> tuple[str, list[float]]:
  """OCR da área que contém todas as imagens da página."""
  area = pymupdf.Rect()
  for info in page.get_image_info():
    area |= pymupdf.Rect(info["bbox"])
  return ocr_regiao(page, area, colunas)


def ocr_regiao(page: pymupdf.Page, area: pymupdf.Rect, colunas: int = 1) -> tuple[str, list[float]]:
  """OCR de uma região da página. Devolve o texto e a confiança de cada trecho."""
  pix = page.get_pixmap(dpi=OCR_DPI, clip=area & page.rect, colorspace=pymupdf.csRGB, alpha=False)
  img = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, 3)

  # Páginas escaneadas giradas (paisagem com o texto a 90°) viram lixo com
  # confiança ~0,6; na orientação certa passa de 0,95. Só tenta girar quando
  # a primeira leitura sai abaixo do limite, e fica com a de maior confiança.
  melhor = None
  for giro in (0, 3, 1, 2):  # rot90: 0°, 270°, 90°, 180°
    girada = np.ascontiguousarray(np.rot90(img, giro))
    resultado = motor_ocr()(girada)
    confianca = float(np.mean(resultado.scores)) if resultado.txts else 0.0
    if melhor is None or confianca > melhor[0]:
      melhor = (confianca, girada.shape[1], resultado)
    if confianca >= MIN_CONFIANCA_ORIENTACAO:
      break
  _, largura, resultado = melhor
  if not resultado.txts:
    return "", []
  if colunas == 2:
    texto = junta_duas_colunas(resultado.boxes, resultado.txts, largura)
  else:
    texto = junta_linhas(resultado.boxes, resultado.txts)
  return texto, list(resultado.scores)


def extrai_texto(pdf_path: str, colunas: int = 1) -> dict:
  """Extrai o texto do PDF. Páginas separadas por \\f. colunas=2 para páginas
  escaneadas em duas colunas (só muda a ordem do texto vindo do OCR).

  Devolve também, para a verificação:
  - paginas: total de páginas do PDF
  - paginas_sem_texto: páginas que terminaram com menos de MIN_CARACTERES
  - paginas_ocr: páginas com imagem grande, em que o OCR foi aplicado
  - ocr_confianca: confiança média do OCR (None se não houve OCR)
  - paginas_baixa_confianca: páginas cuja confiança média do OCR ficou abaixo
    de MIN_CONFIANCA_ORIENTACAO mesmo na melhor rotação (a média da edição esconde isso)
  - paginas_paisagem: páginas mais largas que altas (em Macapá o cabeçalho
    dessas páginas fica na vertical, na borda)
  """
  paginas, paginas_ocr, confiancas, baixa, paisagem = [], [], [], [], []
  with pymupdf.open(pdf_path) as doc:
    for page in doc:
      numero = page.number + 1
      texto = page.get_text()
      if page.rect.width > page.rect.height:
        paisagem.append(numero)
      if area_imagens(page) >= LIMITE_AREA_IMAGEM:
        texto_ocr, scores = ocr_imagens(page, colunas)
        texto = f"{texto}\n{texto_ocr}"
        paginas_ocr.append(numero)
        confiancas.extend(scores)
        if scores and sum(scores) / len(scores) < MIN_CONFIANCA_ORIENTACAO:
          baixa.append(numero)
      paginas.append(texto)
  sem_texto = [i + 1 for i, t in enumerate(paginas) if len(re.sub(r"\s", "", t)) < MIN_CARACTERES]
  return {
    "texto": "\f".join(paginas),
    "paginas": len(paginas),
    "paginas_sem_texto": sem_texto,
    "paginas_ocr": paginas_ocr,
    "ocr_confianca": round(sum(confiancas) / len(confiancas), 3) if confiancas else None,
    "paginas_baixa_confianca": baixa,
    "paginas_paisagem": paisagem,
  }
