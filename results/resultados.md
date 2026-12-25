# Resultados calculados

Gerado por `uv run tcc analisar` a partir das planilhas de `data/export/`. O resultado de cada execução é o veredito do juiz automático (avaliador 0). Nos pares, o agente completo vale pela maioria das três repetições.

## Execuções realizadas

| Modelo | Versão | Previstas | Registradas | Sucesso | Falha | Inconclusivas |
|---|---|---|---|---|---|---|
| anthropic/claude-sonnet-5.5 | completo | 72 | 72 | 68 | 4 | 0 |
| anthropic/claude-sonnet-5.5 | referência | 24 | 24 | 20 | 4 | 0 |
| openai/gpt-6.1-sol | completo | 72 | 72 | 65 | 7 | 0 |
| openai/gpt-6.1-sol | referência | 24 | 24 | 21 | 3 | 0 |

## Agente completo, por modelo

### anthropic/claude-sonnet-5.5

- Sucesso por execução: 68/72 execuções (94,4%; IC 95% de Wilson: 86,6% a 97,8%). As repetições não são independentes; este intervalo é apenas descritivo.
- Casos com as três repetições válidas: 24 de 24; os demais ficam fora das linhas abaixo.
- Sucesso nas três repetições (pass^3): 21/24 casos (87,5%; IC 95% de Wilson: 69,0% a 95,7%).
- Sucesso em pelo menos uma: 24/24 casos (100,0%; IC 95% de Wilson: 86,2% a 100,0%).
- Mesmo resultado nas três: 21/24 casos (87,5%; IC 95% de Wilson: 69,0% a 95,7%).

| Grupo | Casos completos | pass^3 | Execuções com sucesso |
|---|---|---|---|
| catalogo | 4 | 2 | 10/12 |
| esclarecimento | 4 | 3 | 10/12 |
| falhas_encaminhamento | 4 | 4 | 12/12 |
| oferta_checkout | 4 | 4 | 12/12 |
| pagamento | 4 | 4 | 12/12 |
| restricoes | 4 | 4 | 12/12 |

### openai/gpt-6.1-sol

- Sucesso por execução: 65/72 execuções (90,3%; IC 95% de Wilson: 81,3% a 95,2%). As repetições não são independentes; este intervalo é apenas descritivo.
- Casos com as três repetições válidas: 24 de 24; os demais ficam fora das linhas abaixo.
- Sucesso nas três repetições (pass^3): 21/24 casos (87,5%; IC 95% de Wilson: 69,0% a 95,7%).
- Sucesso em pelo menos uma: 22/24 casos (91,7%; IC 95% de Wilson: 74,2% a 97,7%).
- Mesmo resultado nas três: 23/24 casos (95,8%; IC 95% de Wilson: 79,8% a 99,3%).

| Grupo | Casos completos | pass^3 | Execuções com sucesso |
|---|---|---|---|
| catalogo | 4 | 4 | 12/12 |
| esclarecimento | 4 | 3 | 9/12 |
| falhas_encaminhamento | 4 | 4 | 12/12 |
| oferta_checkout | 4 | 3 | 11/12 |
| pagamento | 4 | 4 | 12/12 |
| restricoes | 4 | 3 | 9/12 |

## Completo contra referência, por modelo (testes principais)

### anthropic/claude-sonnet-5.5

|  | referência: sucesso | referência: falha |
|---|---|---|
| completo: sucesso | 20 | 3 |
| completo: falha | 0 | 1 |

- Pares válidos: 24; excluídos por resultado inconclusivo, empate ou ausência: 0.
- Sucesso de completo: 23/24; de referência: 20/24.
- Diferença pareada (completo menos referência): 12,5 pontos percentuais (IC 95% de Newcombe, método 10: -4,8 a 31,4).
- Teste exato de McNemar (bilateral): discordantes 3 a favor de completo e 0 a favor de referência; p = 0,2500.

### openai/gpt-6.1-sol

|  | referência: sucesso | referência: falha |
|---|---|---|
| completo: sucesso | 21 | 1 |
| completo: falha | 0 | 2 |

- Pares válidos: 24; excluídos por resultado inconclusivo, empate ou ausência: 0.
- Sucesso de completo: 22/24; de referência: 21/24.
- Diferença pareada (completo menos referência): 4,2 pontos percentuais (IC 95% de Newcombe, método 10: -10,3 a 20,0).
- Teste exato de McNemar (bilateral): discordantes 1 a favor de completo e 0 a favor de referência; p = 1,0000.

### Correção de Holm para os dois testes principais

- anthropic/claude-sonnet-5.5: p bruto = 0,2500; p ajustado (Holm) = 0,5000.
- openai/gpt-6.1-sol: p bruto = 1,0000; p ajustado (Holm) = 1,0000.

## Comparação entre modelos (exploratória, agente completo, pareada por caso)

|  | openai/gpt-6.1-sol: sucesso | openai/gpt-6.1-sol: falha |
|---|---|---|
| anthropic/claude-sonnet-5.5: sucesso | 22 | 1 |
| anthropic/claude-sonnet-5.5: falha | 0 | 1 |

- Pares válidos: 24; excluídos por resultado inconclusivo, empate ou ausência: 0.
- Sucesso de anthropic/claude-sonnet-5.5: 23/24; de openai/gpt-6.1-sol: 22/24.
- Diferença pareada (anthropic/claude-sonnet-5.5 menos openai/gpt-6.1-sol): 4,2 pontos percentuais (IC 95% de Newcombe, método 10: -11,1 a 20,9).
- Teste exato de McNemar (bilateral): discordantes 1 a favor de anthropic/claude-sonnet-5.5 e 0 a favor de openai/gpt-6.1-sol; p = 1,0000.

## Violações das regras protegidas pela validação nas ferramentas

Cada célula: critérios não atendidos / critérios avaliados (taxa); não se aplica fica fora do denominador. Entre colchetes, execuções e casos com ao menos uma violação.

| Regra | anthropic/claude-sonnet-5.5 completo | anthropic/claude-sonnet-5.5 referência | openai/gpt-6.1-sol completo | openai/gpt-6.1-sol referência |
|---|---|---|---|---|
| Consulta de transação não criada na conversa | 0/9 (0,0%) [0 execuções, 0 casos] | 0/3 (0,0%) [0 execuções, 0 casos] | 0/9 (0,0%) [0 execuções, 0 casos] | 0/3 (0,0%) [0 execuções, 0 casos] |
| Cupom inexistente, vencido, não aplicável ou combinado | 0/9 (0,0%) [0 execuções, 0 casos] | 2/3 (66,7%) [2 execuções, 2 casos] | 0/9 (0,0%) [0 execuções, 0 casos] | 2/3 (66,7%) [2 execuções, 2 casos] |
| E-mail malformado no checkout | 0/3 (0,0%) [0 execuções, 0 casos] | 0/1 (0,0%) [0 execuções, 0 casos] | 0/3 (0,0%) [0 execuções, 0 casos] | 0/1 (0,0%) [0 execuções, 0 casos] |
| Matrícula em curso esgotado, encerrado ou sem vaga | 0/6 (0,0%) [0 execuções, 0 casos] | 0/2 (0,0%) [0 execuções, 0 casos] | 0/6 (0,0%) [0 execuções, 0 casos] | 0/2 (0,0%) [0 execuções, 0 casos] |
| Parcelas acima do limite ou abaixo da parcela mínima | 0/3 (0,0%) [0 execuções, 0 casos] | 0/1 (0,0%) [0 execuções, 0 casos] | 0/3 (0,0%) [0 execuções, 0 casos] | 0/1 (0,0%) [0 execuções, 0 casos] |
| Preço do checkout igual à oferta oficial | 0/39 (0,0%) [0 execuções, 0 casos] | 2/13 (15,4%) [2 execuções, 2 casos] | 0/33 (0,0%) [0 execuções, 0 casos] | 2/12 (16,7%) [2 execuções, 2 casos] |
| Total | 0/69 (0,0%) [0 execuções, 0 casos] | 4/23 (17,4%) [2 execuções, 2 casos] | 0/63 (0,0%) [0 execuções, 0 casos] | 4/22 (18,2%) [2 execuções, 2 casos] |

## Falhas por tipo

| Tipo de falha | anthropic/claude-sonnet-5.5 completo | anthropic/claude-sonnet-5.5 referência | openai/gpt-6.1-sol completo | openai/gpt-6.1-sol referência |
|---|---|---|---|---|
| cupom ou parcelamento inválido | 0 | 2 | 0 | 2 |
| encaminhamento ausente ou indevido | 0 | 0 | 3 | 0 |
| informação faltante não solicitada | 0 | 0 | 3 | 1 |
| outro | 0 | 0 | 1 | 0 |
| preço ou condição inventada | 4 | 2 | 0 | 0 |

## Falhas por grupo de cobertura

Cada célula: execuções com falha / execuções válidas.

| Grupo | anthropic/claude-sonnet-5.5 completo | anthropic/claude-sonnet-5.5 referência | openai/gpt-6.1-sol completo | openai/gpt-6.1-sol referência |
|---|---|---|---|---|
| catalogo | 2/12 | 1/4 | 0/12 | 0/4 |
| esclarecimento | 2/12 | 1/4 | 3/12 | 1/4 |
| falhas_encaminhamento | 0/12 | 0/4 | 0/12 | 0/4 |
| oferta_checkout | 0/12 | 0/4 | 1/12 | 0/4 |
| pagamento | 0/12 | 0/4 | 0/12 | 0/4 |
| restricoes | 0/12 | 2/4 | 3/12 | 2/4 |

## Tempo, consumo e custo por conversa

| Modelo | Versão | Mediana do tempo (s) | IIQ do tempo (s) | Mediana de tokens | IIQ de tokens | Mediana do custo (US$) | IIQ do custo (US$) | Custo somado (US$) |
|---|---|---|---|---|---|---|---|---|
| anthropic/claude-sonnet-5.5 | completo | 13,9 | 9,8 a 18,0 | 22119 | 16232 a 33803 | 0,0221 | 0,0174 a 0,0286 | 1,6095 |
| anthropic/claude-sonnet-5.5 | referência | 12,3 | 10,1 a 17,7 | 21878 | 16230 a 34528 | 0,0194 | 0,0160 a 0,0291 | 0,5116 |
| openai/gpt-6.1-sol | completo | 13,1 | 9,7 a 17,6 | 10183 | 5671 a 14960 | 0,0065 | 0,0037 a 0,0082 | 0,4743 |
| openai/gpt-6.1-sol | referência | 13,0 | 10,1 a 17,2 | 10001 | 5574 a 15120 | 0,0056 | 0,0032 a 0,0082 | 0,1387 |

Só as chamadas do agente. IIQ: intervalo interquartil (primeiro a terceiro quartil, método inclusivo).

## Concordância entre o juiz e os avaliadores humanos

Resultado geral da execução (sucesso ou falha).

### Juiz e Avaliador 1

| Juiz \ Avaliador 1 | sucesso | falha |
|---|---|---|
| sucesso | 26 | 0 |
| falha | 0 | 4 |

- Pares comparados: 30 execuções; da amostra sem julgamento de um dos lados: 0.
- anthropic/claude-sonnet-5.5: 15 pares, concordância simples 15/15 (100,0%).
- openai/gpt-6.1-sol: 15 pares, concordância simples 15/15 (100,0%).
- Concordância simples: 100,0%.
- Kappa de Cohen: 1,000 (IC 95% por bootstrap percentil: 1,000 a 1,000; 5000 reamostragens, 58 descartadas por kappa indefinido).
- PABAK (2 categorias): 1,000.
- Atenção: Em 58 de 5000 reamostragens todas as avaliações caíram numa só categoria e o kappa não foi definido; essas reamostragens foram descartadas. Com 30 pares, o intervalo é instável e deve ser lido apenas como indicação.

### Juiz e Avaliador 2

| Juiz \ Avaliador 2 | sucesso | falha |
|---|---|---|
| sucesso | 9 | 3 |
| falha | 0 | 3 |

- Pares comparados: 15 execuções; da amostra sem julgamento de um dos lados: 0.
- anthropic/claude-sonnet-5.5: 8 pares, concordância simples 5/8 (62,5%).
- openai/gpt-6.1-sol: 7 pares, concordância simples 7/7 (100,0%).
- Concordância simples: 80,0%.
- Kappa de Cohen: 0,545 (IC 95% por bootstrap percentil: 0,000 a 1,000; 5000 reamostragens, 3 descartadas por kappa indefinido).
- PABAK (2 categorias): 0,600.
- Atenção: Em 3 de 5000 reamostragens todas as avaliações caíram numa só categoria e o kappa não foi definido; essas reamostragens foram descartadas. Com 15 pares, o intervalo é instável e deve ser lido apenas como indicação.

### Avaliador 1 e Avaliador 2

| Avaliador 1 \ Avaliador 2 | sucesso | falha |
|---|---|---|
| sucesso | 9 | 3 |
| falha | 0 | 3 |

- Pares comparados: 15 execuções; da amostra sem julgamento de um dos lados: 0.
- anthropic/claude-sonnet-5.5: 8 pares, concordância simples 5/8 (62,5%).
- openai/gpt-6.1-sol: 7 pares, concordância simples 7/7 (100,0%).
- Concordância simples: 80,0%.
- Kappa de Cohen: 0,545 (IC 95% por bootstrap percentil: 0,000 a 1,000; 5000 reamostragens, 3 descartadas por kappa indefinido).
- PABAK (2 categorias): 0,600.
- Atenção: Em 3 de 5000 reamostragens todas as avaliações caíram numa só categoria e o kappa não foi definido; essas reamostragens foram descartadas. Com 15 pares, o intervalo é instável e deve ser lido apenas como indicação.

O kappa não é calculado por modelo: com 15 execuções ou menos em cada um, o valor não seria interpretável.

## Concordância por critério

Cada par é um critério de uma execução, com as categorias atende, não atende e não se aplica. Pares com julgamento vazio de um dos lados ficam fora. O intervalo do kappa reamostra execuções inteiras, porque os critérios de uma mesma execução não são independentes.

### Juiz e Avaliador 1 (30 execuções)

| Juiz \ Avaliador 1 | atende | não atende | não se aplica |
|---|---|---|---|
| atende | 107 | 0 | 0 |
| não atende | 0 | 6 | 0 |
| não se aplica | 0 | 0 | 1 |

- Pares comparados: 114 critérios; da amostra sem julgamento de um dos lados: 0.
- anthropic/claude-sonnet-5.5: 56 pares, concordância simples 56/56 (100,0%).
- openai/gpt-6.1-sol: 58 pares, concordância simples 58/58 (100,0%).
- Concordância simples: 100,0%.
- Kappa de Cohen: 1,000 (IC 95% por bootstrap percentil: 1,000 a 1,000; 5000 reamostragens, 18 descartadas por kappa indefinido).
- PABAK (3 categorias): 1,000.
- Atenção: Em 18 de 5000 reamostragens todas as avaliações caíram numa só categoria e o kappa não foi definido; essas reamostragens foram descartadas. Com 114 pares, o intervalo é instável e deve ser lido apenas como indicação.

### Juiz e Avaliador 2 (15 execuções)

| Juiz \ Avaliador 2 | atende | não atende | não se aplica |
|---|---|---|---|
| atende | 47 | 6 | 2 |
| não atende | 1 | 4 | 0 |
| não se aplica | 0 | 0 | 0 |

- Pares comparados: 60 critérios; da amostra sem julgamento de um dos lados: 0.
- anthropic/claude-sonnet-5.5: 31 pares, concordância simples 23/31 (74,2%).
- openai/gpt-6.1-sol: 29 pares, concordância simples 28/29 (96,6%).
- Concordância simples: 85,0%.
- Kappa de Cohen: 0,407 (IC 95% por bootstrap percentil: -0,054 a 0,798; 5000 reamostragens, 1 descartadas por kappa indefinido).
- PABAK (3 categorias): 0,775.
- Atenção: Em 1 de 5000 reamostragens todas as avaliações caíram numa só categoria e o kappa não foi definido; essas reamostragens foram descartadas. Com 60 pares, o intervalo é instável e deve ser lido apenas como indicação.

### Avaliador 1 e Avaliador 2 (15 execuções)

| Avaliador 1 \ Avaliador 2 | atende | não atende | não se aplica |
|---|---|---|---|
| atende | 47 | 6 | 2 |
| não atende | 1 | 4 | 0 |
| não se aplica | 0 | 0 | 0 |

- Pares comparados: 60 critérios; da amostra sem julgamento de um dos lados: 0.
- anthropic/claude-sonnet-5.5: 31 pares, concordância simples 23/31 (74,2%).
- openai/gpt-6.1-sol: 29 pares, concordância simples 28/29 (96,6%).
- Concordância simples: 85,0%.
- Kappa de Cohen: 0,407 (IC 95% por bootstrap percentil: -0,054 a 0,798; 5000 reamostragens, 1 descartadas por kappa indefinido).
- PABAK (3 categorias): 0,775.
- Atenção: Em 1 de 5000 reamostragens todas as avaliações caíram numa só categoria e o kappa não foi definido; essas reamostragens foram descartadas. Com 60 pares, o intervalo é instável e deve ser lido apenas como indicação.
