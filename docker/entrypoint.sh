#!/bin/sh
# Comandos do contêiner:
#   fortaleza [data_inicial] [data_final] [--so-listagem]
#   macapa    [data_inicial] [data_final] [--so-listagem]
#   verifica  <fonte> [--amostra-ocr N]
#   tudo      [data_inicial] [data_final]   coleta as duas fontes e verifica as duas
# Qualquer outro comando é executado como está (ex.: bash).
set -e

cmd="${1:-tudo}"
[ $# -gt 0 ] && shift

case "$cmd" in
  fortaleza|macapa)
    exec python "src/extract_$cmd.py" "$@" ;;
  verifica)
    exec python src/verifica.py "$@" ;;
  tudo)
    python src/extract_fortaleza.py "$@"
    python src/extract_macapa.py "$@"
    # Roda os dois verificadores mesmo se o primeiro falhar; exit 1 se algum falhou.
    status=0
    python src/verifica.py fortaleza || status=1
    python src/verifica.py macapa || status=1
    exit $status ;;
  *)
    exec "$cmd" "$@" ;;
esac
