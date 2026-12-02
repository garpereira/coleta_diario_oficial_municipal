# Coleta de diários oficiais: Fortaleza (CE) e Macapá (AP)

**Intervalo coletado:** 2026-10-01 a 2026-11-29 (60 dias contando o dia da coleta, 29/11/2026).
**Resultado:** Fortaleza, 38 edições (nº 18409–18446); Macapá, 38 edições (nº 5386–5423).

## Como rodar

É Necessário Python 3.12 e [uv](https://github.com/astral-sh/uv) para rodar os scripts. Instale dependências com `uv sync`. Rode os coletores e o verificador com:

```bash
uv sync

# Coletores
uv run python src/extract_fortaleza.py AAAA-MM-DD AAAA-MM-DD   # padrão: últimos 60 dias
uv run python src/extract_macapa.py    AAAA-MM-DD AAAA-MM-DD

# Verificação
uv run python src/verifica.py fortaleza --amostra-ocr 20         # exit 1 se achar problema
uv run python src/verifica.py macapa
```

### Com Docker

Só é preciso ter o Docker instalado: Python, uv, dependências e modelos do OCR ficam todos dentro da imagem. A pasta `data/` é montada como volume, então a saída fica na sua máquina.

```bash
docker compose build

# Coleta as duas fontes e roda os dois verificadores (padrão: últimos 60 dias)
docker compose run --rm coletor tudo
docker compose run --rm coletor tudo 2026-10-01 2026-11-29

# Comandos individuais (aceitam os mesmos parâmetros descritos abaixo)
docker compose run --rm coletor fortaleza 2026-10-01 2026-11-29
docker compose run --rm coletor macapa 2026-10-01 2026-11-29 --so-listagem
docker compose run --rm coletor verifica fortaleza --amostra-ocr 20
```

| Comando | Equivale a |
|---|---|
| `fortaleza [args]` | `python src/extract_fortaleza.py [args]` |
| `macapa [args]` | `python src/extract_macapa.py [args]` |
| `verifica <fonte> [args]` | `python src/verifica.py <fonte> [args]` |
| `tudo [data_inicial] [data_final]` | os dois coletores e depois os dois verificadores |

O código de saída do contêiner é o do script. Em `tudo`, os dois verificadores sempre rodam, e a saída é 1 se qualquer um deles encontrar erro. Por isso o contêiner pode ser usado direto como etapa de verificação num pipeline de CI/deploy. A imagem usa o fuso `America/Sao_Paulo`, então o `coletado_em` sai com `-03:00`, igual à execução local.

### Parâmetros dos coletores (`extract_fortaleza.py` e `extract_macapa.py`)

Os dois coletores aceitam os mesmos parâmetros:

```
uv run python src/extract_<fonte>.py [data_inicial] [data_final] [--so-listagem]
```

| Parâmetro | Tipo | Padrão | O que faz |
|---|---|---|---|
| `data_inicial` | posicional, `AAAA-MM-DD` | hoje − 59 dias | Primeiro dia do intervalo (inclusivo). |
| `data_final` | posicional, `AAAA-MM-DD` | hoje | Último dia do intervalo (inclusivo). |
| `--so-listagem` | flag | desligada | Consulta a fonte e grava só a listagem em `data/raw/<fonte>.json`. Não baixa PDFs, não extrai texto e não gera o `.jsonl`. |

- **`data_inicial` / `data_final`**: as datas são posicionais, sem nome de flag. Passe as duas, só a inicial (a final fica sendo hoje) ou nenhuma. Sem datas, o coletor busca os últimos 60 dias contando hoje. Se `data_inicial` for maior que `data_final`, o script para com erro. Em Macapá o site exclui a data inicial da busca, então o coletor pede um dia a mais em cada ponta e filtra localmente. O intervalo informado aqui é sempre inclusivo nas duas pontas.
- **`--so-listagem`**: faz só as requisições de listagem. É rápido, serve para conferir quantas edições existem no intervalo antes de rodar a coleta completa, que baixa os PDFs e roda OCR. Sem essa flag, o coletor também baixa os PDFs em `data/pdf/<fonte>/`, extrai o texto e grava `data/<fonte>.jsonl`. Em Fortaleza, a remoção de republicações duplicadas (feita pelo hash do PDF) só acontece com o download. Por isso a listagem gerada com `--so-listagem` pode conter essas duplicatas.

Exemplos:

```bash
uv run python src/extract_fortaleza.py                           # últimos 60 dias, coleta completa
uv run python src/extract_macapa.py 2026-10-01 2026-11-29        # intervalo fixo
uv run python src/extract_macapa.py 2026-11-01                   # de 01/11 até hoje
uv run python src/extract_fortaleza.py 2026-10-01 2026-11-29 --so-listagem
```

### Parâmetros do verificador (`verifica.py`)

```
uv run python src/verifica.py <fonte> [--amostra-ocr N]
```

| Parâmetro | Tipo | Padrão | O que faz |
|---|---|---|---|
| `fonte` | posicional, obrigatório | — | `fortaleza` ou `macapa`. Lê `data/<fonte>.jsonl` e `data/raw/<fonte>.json`. |
| `--amostra-ocr N` | inteiro | `0` (desligado) | Sorteia `N` páginas que tiveram texto nativo (não OCR) e passa OCR na página inteira, para conferir se o texto extraído está completo. |

- **`fonte`**: define quais arquivos são verificados. A coleta da fonte precisa ter rodado antes, sem `--so-listagem`. O verificador confere completude (paginação e numeração contínua), duplicatas, legibilidade do texto, número e data no cabeçalho do PDF e os metadados de cada edição.
- **`--amostra-ocr N`**: é uma conferência independente do texto nativo. Para cada página sorteada, mede quanto das palavras lidas pelo OCR aparece no texto extraído. Abaixo de 85% vira erro. Precisa dos PDFs em `data/pdf/<fonte>/`, que só existem localmente depois da coleta e não vão para o git. Páginas sem PDF viram aviso e são puladas. O sorteio usa semente fixa, então a mesma amostra se repete entre execuções. Cada página leva alguns segundos de OCR. Faz mais sentido em Fortaleza, onde quase tudo é texto nativo. Em Macapá a maioria das páginas já passa por OCR e quase não sobra página para sortear.

O verificador termina com **exit 0** se não encontrou erros e **exit 1** se encontrou algum. Avisos (incluindo os problemas da própria fonte listados em `EXCECOES`) aparecem no relatório, mas não mudam o código de saída.

Saída: `data/<fonte>.jsonl`, uma edição por linha. JSONL porque cada linha é independente: lê em streaming e vai direto para um indexador. A listagem crua da fonte fica em `data/raw/`.

## Como cada fonte funciona

**Fortaleza:**

- `POST /api/search` por ano, permite envio de payload de 200 itens por página, diminuindo a paginação e conseguentemente a quantidade de requests necessárias;

- Response retorna um json contendo a estrutura de cada diário. A informação de tipo do diário é obtida por essa estrutura, pesquisando diários mais antigos observei que suplemento é marcado no arquivo/número (`Suplemento - … - 18175.pdf`, `18175s`); o que facilitou a atribuição de seu tipo.

- Permite busca por ano e mês. Buscas com menos de ~5 s de intervalo disparam captcha; o coletor espera 6 s e, se aparecer, para, sem contornar.

- Arquivos PDFs em sua grande maioria muito bem estruturados e quase sempre formado somente por texto. Mas alguns diários podem conter imagens, principalmente documentos escaneados (ex de balancetes)

- Achados: Alguns diários são republicados, gerando duplicidade, mudando seu nome com um `-t' ou algum adicional de string, mas com o mesmo número de edição, mesma quantidade de bytes informada e mesmo arquivo.pdf.

**Macapá:**

- Componente Livewire. `POST /livewire/update`, permite o envio de payload com ou sem data específica, retornando todos os registrios de diários do site, possui token de sessão. A pesquisa utiliza uma chamada de método `search` para requisitar os dados;

- Retorna estrutura json contendo informações dos diários, paginada. O método `setPage` permite avançar na paginação 15 itens por página.

- Achados: **a busca exclui a data inicial**, o site retornar resultados `ENTRE` a data inserida e por isso coloquei o coletor para buscar com um dia de folga em cada ponta e filtra localmente. O `id` não é único: o campo título pode conter informações se é diário suplementar. Os PDFs em sua grande parte são escaneados em duas colunas; alguns arquivos possuem pré-processamento de OCR; pode conter páginas do PDF giradas.

- O suplemento é marcado pelo sufixo "-A" no título (`5234-A`: mesmo número e dia da normal, arquivo separado)

Não achei edição extra em nenhuma fonte, e não houve suplemento no intervalo da pesquisa.
Procurei fazer o menor número de requisições para obter os dados de interesse, respeitando os limites.

## Como sei que não faltou nenhuma edição

1. **Paginação completa:** Fortaleza informou 267 itens em 2026 e recebi 267.
2. **Numeração contínua** nas duas fontes, sem lacunas.
3. **Número e data de cada edição conferidos no cabeçalho do PDF.**
4. **Texto completo:**

- páginas do texto = páginas do PDF;
- nenhuma página vazia, OCR com confiança ≥ 0,85 em cada página;
- proporção de letras e palavras comuns;
- em Fortaleza, 20 páginas sorteadas conferidas contra OCR da página inteira (90–100%).

6. **O verificador pega erros:** 12 defeitos plantados terminaram com exit 1. Três problemas da própria fonte, conferidos na imagem, estão em `EXCECOES` e aparecem como aviso.

## Limites

- **O que quebraria primeiro:** Ambos extratores possuem soluções aplicadas a sua estrutura individual, então, caso uma nova fonte de diário fosse incluída, da forma como está a estrutura lógica da solução hoje, seria necessário atacar individualmente o novo problema. Agora, se a estrutura das fontes que já estão em funcionamento mudasse, bom, como a requisição e obenção dos dados está totalmente dependente da estrutura json que as fontes estão retornando, acho que seria isso que faria o algoritmo deixar de funcionar.

- **Parte mais frágil:** Não ter um tratamento robusto para exceções decorrente de falha de conexão com a fonte, se houver uma variação no tempo de conexão, não permitindo que o tempo de timeout seja suficiente para lidar, o algoritmo vai retornar uma exceção e vai parar, sendo que essa é a parte crucial da proposta da solução desse problema, garantr uqe as fontes sejam obtidas, para que a extração posteriore de seus dados seja realizada.

- **Com mais tempo:** Testaria mais ténicas de extração de conteúdo dos PDFs para garantir maior confiança que os dados foram obtidos de forma íntegra. Separaria melhor as responsabilidades de cada método. Faria uma rotina de testes mais robusta. Testaria utilizar docling com Pydantic com técnicas de extração estrututrada de dados, identificando os campos dos documentos, e criando templates de extrações. Testaria outros modelos de OCR. Utilizaria de agents para observação contínua e aprendizado com documentos de exemplos e saídas esperadas, enfim kk, acho que daria pra fazer muito mais coisa e aprender bastante também.

## Uso de IA

Usei o Claude Code.

- **A IA escreveu** a extração de texto com OCR seletivo, a ordem em duas colunas, o tratamento de rotação, a saída JSONL e o verificador, procurei entender o que foi feito e como estava sendo aplicado nos documentos as abordagens sugeridas.

- **Eu** investiguei as duas fontes (API e captcha de Fortaleza, protocolo Livewire de Macapá), e construi o modelo inicial de extração, encontrei os exemplos de suplemento e escolhi o OCR medindo alternativas: rapidocr + OpenVINO, ~3 s/página. Testei o docling com o mesmo motor: mesmo texto, 2x mais lento e pior em páginas giradas.

- **Cortei** A sugestão detecção de "extra" pelo cabeçalho, sem caso real para validar, conferência busca × abas mensais de Macapá, que achou a data inicial exclusiva, mas virou complexidade depois da correção, porque adicionava uma camada de extração na fonte que não contribuiu para a melhoria da abordagem do problema.

Foi muito interessante aplicar essas abordagens em cima desse problema proposto. Aprendi novas habilidades, principalmente com o uso de modelos de OCR e nova smadeiras de estruturar uma solução, atacando de forma mais efetiva o problema em questão.
