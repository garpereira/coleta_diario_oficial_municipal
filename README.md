# coleta_diario_oficial_municipal

- Provar que está completo
- Coletar os últimos 60 dias a partir da data de execução

Estrutura dos dados coletados:

- Data de publicação e número da edição
- Tipo: normal, extra ou suplemento, mapeando outros tipos para esses três e explicando o mapeamento no README
- Normal: Edição regular do diário oficial, ou seja, a edição publicada em um dia útil, e horário normal de funcionamento do órgão público.
- Extra: Edição extraordinária do diário oficial, publicada fora do horário normal de funcionamento do órgão público (qualquer hora ou dia [inclusive fins de semana]), geralmente para tratar de assuntos urgentes ou relevantes.
- Suplemento: Edição complementar da edição normal do diário oficial, publicada no mesmo dia.
- URL do documento original (PDF ou página)
- Texto completo extraído do documento
- Data e hora da coleta, com fuso horário (ISO 8601)

# Perguntas

O texto deve ser apenas extraído e pronto?
É necessário fazer algum tipo de estruturação de como os documentos estão organizados, como por exemplo, por processo, extrato de termo, portaria, etc? Ou apenas o texto completo extraído do documento é suficiente?

# Como cada fonte funciona e o que descobri sobre elas:

## Diário Oficial de Fortaleza (CE)

Os arquivos PDF do diário oficial de Fortaleza possuem as informações de data, número do diário. Não possui explicitamente qual o tipo de diário, mas é possível inferir através da data de publicação.
O desafio é a estrutura: duas colunas, atos separados por \*\*\* \*\*\* \*\*\* e a ordem de leitura.
Os arquivos possuem tabelas e imagens,

## Diário Oficial de Macapá (AP)

Os arquivos PDF do diário oficial de Macapá possuem as informações de data, número do diário, não possui explicitamente qual o tipo de diário, mas é possível inferir através da data de publicação.

É possível que o arquivo esteja disponibilizado na forma como documento digitalizado, ou seja, como uma imagem, e não como um texto pesquisável. Nesse caso, será necessário utilizar téncnicas de OCR (Optical Character Recognition) para extrair o texto do documento.

## Resumo o que fazer

O ideal é fazer uma verificação página a página, verificando se a página contém texto pesquisável ou se é uma imagem. Caso seja uma imagem, será necessário aplicar técnicas de OCR para extrair o texto.
