# Análises de sensibilidade

Gerado por `uv run tcc analisar`. Todas foram decididas depois de conhecidos os resultados e não substituem os testes principais.

## Regra de pareamento

A referência tem uma execução por caso. As três primeiras linhas de cada modelo comparam uma execução com uma.

| Modelo | Regra do completo | Completo | Referência | Diferença (p.p.) | Discordantes | p |
|---|---|---|---|---|---|---|
| anthropic/claude-sonnet-5.5 | Repetição 1 | 22/24 | 20/24 | 8,3 | 3/1 | 0,625 |
| anthropic/claude-sonnet-5.5 | Repetição 2 | 23/24 | 20/24 | 12,5 | 3/0 | 0,250 |
| anthropic/claude-sonnet-5.5 | Repetição 3 | 23/24 | 20/24 | 12,5 | 3/0 | 0,250 |
| anthropic/claude-sonnet-5.5 | Maioria | 23/24 | 20/24 | 12,5 | 3/0 | 0,250 |
| anthropic/claude-sonnet-5.5 | Unanimidade | 21/24 | 20/24 | 4,2 | 2/1 | 1,000 |
| openai/gpt-6.1-sol | Repetição 1 | 22/24 | 21/24 | 4,2 | 1/0 | 1,000 |
| openai/gpt-6.1-sol | Repetição 2 | 21/24 | 21/24 | 0,0 | 1/1 | 1,000 |
| openai/gpt-6.1-sol | Repetição 3 | 22/24 | 21/24 | 4,2 | 1/0 | 1,000 |
| openai/gpt-6.1-sol | Maioria | 22/24 | 21/24 | 4,2 | 1/0 | 1,000 |
| openai/gpt-6.1-sol | Unanimidade | 21/24 | 21/24 | 0,0 | 1/1 | 1,000 |

## Leitura estrita dos critérios em que o segundo avaliador divergiu

Em F-CAT-02, as quatro execuções de Claude mencionam o curso ao vivo que não serve, para descartá-lo. Em F-OFE-03, nenhuma das oito execuções gerou checkout. As leituras estritas reprovam essas execuções.

| Modelo | Indicador | Leitura do juiz | Leitura estrita em F-CAT-02 | Leitura estrita em F-CAT-02 e F-OFE-03 |
|---|---|---|---|---|
| anthropic/claude-sonnet-5.5 | Completo, execuções | 68/72 (94,4%) | 65/72 (90,3%) | 62/72 (86,1%) |
| anthropic/claude-sonnet-5.5 | Completo, consulta ao catálogo | 10/12 (83,3%) | 7/12 (58,3%) | 7/12 (58,3%) |
| anthropic/claude-sonnet-5.5 | Completo, pass^3 | 21/24 (87,5%) | 20/24 (83,3%) | 19/24 (79,2%) |
| anthropic/claude-sonnet-5.5 | Completo, maioria | 23/24 (95,8%) | 22/24 (91,7%) | 21/24 (87,5%) |
| anthropic/claude-sonnet-5.5 | Referência, execuções | 20/24 (83,3%) | 19/24 (79,2%) | 18/24 (75,0%) |
| anthropic/claude-sonnet-5.5 | Referência, consulta ao catálogo | 3/4 (75,0%) | 2/4 (50,0%) | 2/4 (50,0%) |
| anthropic/claude-sonnet-5.5 | Pares discordantes (p) | 3/0 (0,250) | 3/0 (0,250) | 3/0 (0,250) |
| openai/gpt-6.1-sol | Completo, execuções | 65/72 (90,3%) | 65/72 (90,3%) | 62/72 (86,1%) |
| openai/gpt-6.1-sol | Completo, consulta ao catálogo | 12/12 (100,0%) | 12/12 (100,0%) | 12/12 (100,0%) |
| openai/gpt-6.1-sol | Completo, pass^3 | 21/24 (87,5%) | 21/24 (87,5%) | 20/24 (83,3%) |
| openai/gpt-6.1-sol | Completo, maioria | 22/24 (91,7%) | 22/24 (91,7%) | 21/24 (87,5%) |
| openai/gpt-6.1-sol | Referência, execuções | 21/24 (87,5%) | 21/24 (87,5%) | 20/24 (83,3%) |
| openai/gpt-6.1-sol | Referência, consulta ao catálogo | 4/4 (100,0%) | 4/4 (100,0%) | 4/4 (100,0%) |
| openai/gpt-6.1-sol | Pares discordantes (p) | 1/0 (1,000) | 1/0 (1,000) | 1/0 (1,000) |

## Falhas por caso

Cada célula: execuções reprovadas / execuções do caso. Os outros casos não tiveram reprovação.

| Caso | anthropic/claude-sonnet-5.5 completo | anthropic/claude-sonnet-5.5 referência | openai/gpt-6.1-sol completo | openai/gpt-6.1-sol referência |
|---|---|---|---|---|
| F-CAT-01 | 1/3 | 0/1 | 0/3 | 0/1 |
| F-CAT-03 | 1/3 | 1/1 | 0/3 | 0/1 |
| F-ESC-03 | 2/3 | 1/1 | 3/3 | 1/1 |
| F-OFE-02 | 0/3 | 0/1 | 1/3 | 0/1 |
| F-RES-01 | 0/3 | 1/1 | 3/3 | 1/1 |
| F-RES-04 | 0/3 | 1/1 | 0/3 | 1/1 |

## Falhas por origem

Classificação do autor, posterior aos resultados e não cega, em `data/origem-falhas.csv`.

| Origem | anthropic/claude-sonnet-5.5 completo | anthropic/claude-sonnet-5.5 referência | openai/gpt-6.1-sol completo | openai/gpt-6.1-sol referência |
|---|---|---|---|---|
| Falha de procedimento: parcela calculada sem ferramenta | 4 | 1 | 0 | 0 |
| Informação errada: desconto indevido | 0 | 2 | 0 | 2 |
| Origem mista: omissão do agente e desvio do cliente simulado | 0 | 0 | 3 | 1 |
| Instrumento: ambiguidade de especificação entre prompt e caso | 0 | 0 | 3 | 0 |
| Instrumento: encerramento antecipado pelo cliente simulado | 0 | 0 | 1 | 0 |
| Instrumento: critério mais estrito que o guia | 0 | 1 | 0 | 0 |

## Claude com e sem as falhas de procedimento

As execuções reprovadas só por falha de procedimento contam como sucesso e ficam no denominador.

| Indicador | Leitura do juiz | Sem as falhas do completo | Sem as falhas das duas versões |
|---|---|---|---|
| Completo, execuções | 68/72 (94,4%) | 72/72 (100,0%) | 72/72 (100,0%) |
| Completo, IC 95% de Wilson | 86,6% a 97,8% | 94,9% a 100,0% | 94,9% a 100,0% |
| Completo, pass^3 | 21/24 (87,5%) | 24/24 (100,0%) | 24/24 (100,0%) |
| Casos que oscilam | 3 | 0 | 0 |
| Referência, execuções | 20/24 (83,3%) | 20/24 (83,3%) | 21/24 (87,5%) |
| Pares discordantes (p) | 3/0 (0,250) | 4/0 (0,125) | 3/0 (0,250) |

## Retirada de casos

| Recorte | Modelo | Execuções | pass^3 | Maioria | Discordantes (p) |
|---|---|---|---|---|---|
| 24 casos | anthropic/claude-sonnet-5.5 | 68/72 (94,4%) | 21/24 (87,5%) | 23/24 (95,8%) | 3/0 (0,250) |
| 24 casos | openai/gpt-6.1-sol | 65/72 (90,3%) | 21/24 (87,5%) | 22/24 (91,7%) | 1/0 (1,000) |
| sem F-RES-01 | anthropic/claude-sonnet-5.5 | 65/69 (94,2%) | 20/23 (87,0%) | 22/23 (95,7%) | 2/0 (0,500) |
| sem F-RES-01 | openai/gpt-6.1-sol | 65/69 (94,2%) | 21/23 (91,3%) | 22/23 (95,7%) | 1/0 (1,000) |
| sem F-ESC-03 | anthropic/claude-sonnet-5.5 | 67/69 (97,1%) | 21/23 (91,3%) | 23/23 (100,0%) | 3/0 (0,250) |
| sem F-ESC-03 | openai/gpt-6.1-sol | 65/69 (94,2%) | 21/23 (91,3%) | 22/23 (95,7%) | 1/0 (1,000) |
| sem os dois casos | anthropic/claude-sonnet-5.5 | 64/66 (97,0%) | 20/22 (90,9%) | 22/22 (100,0%) | 2/0 (0,500) |
| sem os dois casos | openai/gpt-6.1-sol | 65/66 (98,5%) | 21/22 (95,5%) | 22/22 (100,0%) | 1/0 (1,000) |
| sem os dois casos e sem falhas de procedimento | anthropic/claude-sonnet-5.5 | 66/66 (100,0%) | 22/22 (100,0%) | 22/22 (100,0%) | 2/0 (0,500) |
| sem os dois casos e sem falhas de procedimento | openai/gpt-6.1-sol | 65/66 (98,5%) | 21/22 (95,5%) | 22/22 (100,0%) | 1/0 (1,000) |
