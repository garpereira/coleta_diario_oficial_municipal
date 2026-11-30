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
