FROM python:3.12-slim-bookworm

# Mesma versão do uv usada para gerar o uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    TZ=America/Sao_Paulo

# libglib/libgomp: usadas pelo OpenCV e pelo OpenVINO; tzdata: coletado_em com fuso de Brasília.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 tzdata \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependências primeiro: a camada só é refeita quando o uv.lock muda.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
ENV PATH="/app/.venv/bin:$PATH"

# Baixa os modelos do OCR durante o build, para a execução não depender disso.
COPY src/texto_pdf.py src/
RUN python -c "import sys; sys.path.insert(0, 'src'); from texto_pdf import motor_ocr; motor_ocr()"

COPY src/ src/
RUN uv sync --frozen --no-dev

COPY docker/entrypoint.sh /usr/local/bin/entrypoint
RUN chmod +x /usr/local/bin/entrypoint

ENTRYPOINT ["entrypoint"]
CMD ["tudo"]
