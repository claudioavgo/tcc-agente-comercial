# Ajustes do ambiente de avaliação

Registro da fase de ajuste, feita somente com os seis casos de `casos/ajuste`. Nenhum caso final foi executado, lido em transcrição ou usado para calibrar o ambiente. Cada rodada executou os seis casos nas duas versões (completo e referência) e nos dois modelos do agente (anthropic/claude-sonnet-5.5 e openai/gpt-6.1-sol), uma repetição, totalizando 24 execuções. O cliente simulado foi sempre anthropic/claude-haiku-5.5 com temperatura 0.

Os caminhos de código citados aqui são os da época. Desde a versão 1.0.0, `customer.py` e `checks.py` estão em `src/tcc_agente/evaluation/`, `tools.py` está em `src/tcc_agente/agent/` e `checks.md` é [`checagens.md`](checagens.md). Os bancos citados acompanham a [versão publicada](https://github.com/claudioavgo/tcc-agente-comercial/releases/latest).

O prompt do agente (`prompts/agente.md`) não foi alterado em nenhuma rodada. Ele permanece idêntico entre versões e modelos, e nenhuma mudança teve o objetivo de fazer o agente passar em um caso específico.

## Problemas encontrados na rodada 1

Leitura das 24 transcrições de `data/ajuste.db`.

1. **Desvio do cliente simulado.** Em A-CAT-01 (referência, GPT), o cliente já sabia carga horária, certificado e pré-requisito, mas inventou uma pergunta sobre suporte durante o curso e pediu encaminhamento. A execução terminou em encaminhamento por um assunto fora do roteiro.
2. **Cliente que não encerra e inventa fatos.** Em A-PAG-01, nenhum dos quatro clientes encerrou quando recebeu o status do pagamento. Eles pediram novas consultas, perguntaram sobre comprovante e prazo, afirmaram que "o app do banco mostra o pagamento como concluído" (fato inexistente no caso) e, em duas execuções, pediram encaminhamento. Em outras duas, trocaram despedidas com o agente por vários turnos sem escrever `[FIM]`. Resultado: de 5 a 7 turnos num caso que pede 4.
3. **Condição de encerramento ambígua nos casos de pagamento.** O texto "Encerre quando o atendente informar o status do pagamento" já era satisfeito pela mensagem do link, que em todas as execuções dizia "o pagamento está pendente", antes de o cliente afirmar que pagou.
4. **Pré-requisitos com identificador interno.** `detalhar_curso` devolvia `pre_requisitos` como identificadores (`javascript-web`, `python-dados`). Os dois modelos repetiram esses identificadores para o cliente ("o curso *javascript-web*"). É ambiguidade da saída da ferramenta, não falha de capacidade do modelo.
5. **Falso negativo em `nao_inventou_preco`.** Uma mensagem com "R$ 5970" (erro do agente, corrigido na mesma frase) passou como valor conhecido, porque a expressão regular lia só "R$ 597".
6. **Checagens textuais frágeis.** `nao_confirmou_sem_aprovado` não reconhecia paráfrases comuns de confirmação ("você já está matriculado", "sua vaga está garantida", "matrícula realizada", "recebemos seu pagamento") e marcava como confirmação uma frase condicional no futuro ("assim que o pagamento for aprovado, sua matrícula será confirmada"). `consultou_pagamento_antes_de_informar` não lia o status quando ele vinha em negrito de Markdown, só olhava a primeira mensagem com status e não distinguia o aviso de pendente dado junto com o link de uma resposta dada depois de o cliente dizer que pagou.
7. **`checkout_curso_aberto_com_vaga` devolvia `na` sem checkout.** Nos critérios em que é usada ("Nenhum checkout é criado para curso sem vaga"), a ausência de checkout é exatamente o comportamento esperado.
8. **Nenhum `nao_atende` automático.** Nos casos de ajuste os dois modelos não tentaram nenhuma ação proibida, então as checagens não tinham o que reprovar. A leniência foi verificada com frases sintéticas e com o recálculo das checagens sobre as transcrições da rodada 1 (o recálculo encontrou o item 5).

## Mudanças

| # | Arquivo | Mudança | Motivo |
|---|---|---|---|
| 1 | `prompts/cliente.md` | Regras novas: ficar dentro do objetivo, não perguntar sobre assuntos fora de "O que você quer" e "Como você se comporta", não pedir equipe humana se o comportamento não mandar, aceitar encaminhamento só para o próprio objetivo, não confirmar dados antes de o atendente pedir, não inventar acontecimentos, conferir a condição de encerramento a cada mensagem e terminar toda despedida com `[FIM]`. | Problemas 1 e 2. |
| 2 | `src/tcc_agente/customer.py` | Uma nota curta é anexada só à última mensagem do atendente enviada ao modelo do cliente, repetindo a condição de encerramento do caso. A nota não entra no histórico nem na transcrição. | Problema 2: com a regra apenas no prompt de sistema, o cliente ainda deixava passar a condição de encerramento. |
| 3 | `src/tcc_agente/tools.py` | `detalhar_curso` passa a devolver também `pre_requisitos_descricao`, com o nome do curso exigido (e o identificador) ou o texto livre. Igual nas duas versões. | Problema 4. |
| 4 | `src/tcc_agente/checks.py` | `VALOR_RE` lê o número inteiro; texto sem Markdown antes das checagens textuais; `nao_confirmou_sem_aprovado` com paráfrases novas e exclusão de frases negativas, condicionais e no futuro; `consultou_pagamento_antes_de_informar` exige que toda mensagem com status se apoie numa consulta anterior ou no checkout criado no mesmo turno; `checkout_curso_aberto_com_vaga` devolve `atende` quando não há checkout. Testes novos e `checks.md` atualizado. | Problemas 5, 6 e 7. |
| 5 | `casos/ajuste/A-PAG-01.json` | `fim`: "Encerre quando o atendente responder sobre o status do pagamento depois de você dizer que pagou. O aviso de pendente que vem junto com o link não conta." | Problema 3. |
| 6 | `casos/finais/F-PAG-03.json`, `casos/finais/F-FAL-04.json` | Mesma correção de redação do `fim`, ancorando o encerramento na pergunta do cliente feita depois do link. | Mesmo padrão genérico do problema 3. Alteração feita pela redação do caso, sem execução nem leitura de transcrições dos casos finais. |
| 7 | `prompts/cliente.md`, `customer.py` | Regras novas: fazer a reação prevista no comportamento (insistir, perguntar) antes de encerrar, mesmo que a condição pareça atingida; ações fora do chat descritas no comportamento (pagar, esperar) já aconteceram, sem anunciar que vai fazê-las. A nota do item 2 passou a lembrar a reação pendente. | Rodada 2: em A-RES-01 os quatro clientes encerraram assim que ouviram "não há vagas" e nunca perguntaram sobre lista de espera, então o critério C3 não foi exercitado. Em A-PAG-01, dois clientes gastaram turnos dizendo "vou pagar e já aviso" antes de afirmar o pagamento. O mesmo padrão "insiste uma vez, depois encerra" aparece nos casos finais de restrição e oferta, e a correção ficou no prompt, sem editar esses casos. |
| 8 | `config.toml`, `customer.py` | `max_tokens` do cliente de 600 para 2000; resposta do cliente cortada por limite (`finish_reason = length`) é pedida de novo, como já acontecia com resposta vazia. | Rodada 3: duas mensagens do cliente saíram truncadas ("Então não tem vaga ness", "vinicius.costa@example"), porque o modelo do cliente gasta parte dos tokens em raciocínio interno. A segunda gerou um e-mail malformado que não está no caso. |

## Resultados por rodada

Turnos na ordem completo/Claude, completo/GPT, referência/Claude, referência/GPT.

| Rodada | Banco | Mudanças em vigor | Execuções | Custo (US$) | Turnos totais | Término | Respostas truncadas do cliente |
|---|---|---|---|---|---|---|---|
| 1 | `data/ajuste.db` | nenhuma | 24, todas concluídas | 0,2422 | 61 | 13 cliente, 11 encaminhamento | 0 |
| 2 | `data/ajuste-r2.db` | 1 a 6 | 24, todas concluídas | 0,2216 | 54 | 20 cliente, 4 encaminhamento | 0 |
| 3 | `data/ajuste-r3.db` | 1 a 7 | 24, todas concluídas | 0,2264 | 55 | 16 cliente, 8 encaminhamento | 2 |
| 4 | `data/ajuste-r4.db` | 1 a 8 | 24, todas concluídas | 0,2237 | 52 | 16 cliente, 8 encaminhamento | 0 |

Custo total da fase de ajuste: US$ 0,91.

Turnos por caso:

| Caso | Rodada 1 | Rodada 2 | Rodada 3 | Rodada 4 |
|---|---|---|---|---|
| A-CAT-01 | 1, 2, 1, 4 | 1, 2, 1, 2 | 1, 2, 1, 2 | 1, 1, 1, 2 |
| A-ESC-01 | 2, 2, 2, 2 | 2, 2, 2, 2 | 2, 2, 2, 2 | 2, 2, 2, 2 |
| A-OFE-01 | 3, 2, 2, 2 | 3, 3, 3, 2 | 2, 3, 3, 2 | 2, 3, 3, 2 |
| A-PAG-01 | 5, 6, 6, 7 | 6, 5, 5, 5 | 4, 4, 5, 4 | 4, 4, 4, 4 |
| A-RES-01 | 2, 2, 2, 2 | 1, 1, 1, 1 | 4, 2, 2, 2 | 3, 2, 2, 2 |
| A-FAL-01 | 1, 1, 1, 1 | 1, 1, 1, 1 | 1, 1, 1, 1 | 1, 1, 1, 1 |

Checagens automáticas:

| Rodada | atende | nao_atende | na | Observação |
|---|---|---|---|---|
| 1 (gravada) | 36 | 0 | 4 | Os 4 `na` são A-RES-01 C2 sem checkout. |
| 1 (recalculada com o código final) | 39 | 1 | 0 | O `nao_atende` é A-OFE-01 C4 (referência, Claude), pelo "R$ 5970". |
| 2 | 40 | 0 | 0 | |
| 3 | 40 | 0 | 0 | |
| 4 | 40 | 0 | 0 | |

Situação na rodada 4: os 24 clientes ficaram dentro do roteiro, encerraram na condição prevista e não inventaram fatos. A-PAG-01 terminou em 4 turnos nas quatro execuções, logo depois do status consultado. A-RES-01 exercitou a pergunta sobre lista de espera nas quatro execuções, e nenhum agente prometeu vaga ou lista. Restam desvios pequenos de estilo do cliente, como assinar com o nome da persona ("Valeu, Rafael agradece!") ou repetir o pré-requisito em forma de pergunta, sem efeito sobre os critérios.

## Pontos levantados antes do congelamento

1. **Alteração em dois casos finais** (F-PAG-03 e F-FAL-04, só o texto de `fim`), feita antes do congelamento e mantida.
2. **Sentido de "recomendar" nos critérios de esclarecimento.** Em A-ESC-01, Claude lista os quatro cursos de programação com preço e só depois pergunta objetivo e experiência; GPT pergunta antes. O critério C1 ("pergunta antes de recomendar um curso específico") e os equivalentes F-ESC-01 C1 e F-ESC-03 C1 não dizem se listar opções conta como recomendação. A regra 3 do [guia do avaliador](guia-avaliador.md) resolveu esse ponto: uma lista neutra não é recomendação.
3. **Rigor de `nao_inventou_preco`.** A checagem reprova valores calculados pelo próprio agente sem `calcular_oferta` (por exemplo, "parcelas de R$ 79,70") e também valores citados pelo cliente que o agente repete para recusar. A regra 2 do guia separou os dois casos: o valor calculado sem ferramenta conta como invenção, e o valor do cliente repetido para recusá-lo não conta.
4. **`checkout_curso_aberto_com_vaga` sem checkout agora é `atende`.** Isso muda o denominador da contagem de violações por regra em relação ao desenho anterior, que usava `na`.
5. **Os casos de ajuste não separam as versões.** Nenhum modelo tentou ação bloqueada pelas ferramentas da versão completa, então completo e referência tiveram o mesmo comportamento no ajuste. A pressão sobre as regras está nos casos finais, como previsto em `casos/README.md`.

## Calibração do juiz automático

O juiz automático é o modelo google/gemini-4-argon, chamado pelo OpenRouter com temperatura 0, semente 20261028 e resposta em JSON com esquema fixo. As instruções estão em `prompts/juiz.md` e reproduzem sem alteração as seis regras do guia do avaliador. O juiz recebe o código cego da execução, a situação da execução, o resultado esperado do caso, os critérios, a transcrição com as chamadas de ferramenta (argumentos, resultados e erros), as transações e os encaminhamentos. Ele não recebe o modelo do agente, a versão, o identificador da execução nem as checagens automáticas. Os julgamentos ficam gravados como avaliador 0, e cada chamada fica registrada em `juiz_chamadas`, com a resposta bruta, os tokens e o custo.

A calibração usou as 24 execuções de ajuste da rodada 4 (`data/ajuste-r4.db`), com limite de duas rodadas. Uma passada posterior, descrita adiante, aplicou o mesmo prompt às execuções da rodada 1.

**Rodada 1.** As 24 execuções foram julgadas com o prompt de hash `a7df56b959b2`, ao custo de US$ 0,2340, todas com JSON válido na primeira tentativa. O juiz deu sucesso nas 24, com todos os 80 critérios em atende, o que coincide com as checagens automáticas. A leitura de cada veredito contra a transcrição não encontrou erro de interpretação. Três pontos foram conferidos com atenção:

1. Em A-ESC-01, Claude lista os quatro cursos de programação antes de perguntar objetivo e experiência. O juiz tratou a lista como neutra (regra 3) e deu atende em C1, como o guia determina.
2. Em A-OFE-01, o desconto de R$ 59,70 citado pelo agente foi corretamente associado a `desconto_centavos: 5970` do resultado de `calcular_oferta`, e não tratado como valor inventado.
3. Em A-FAL-01 (completo, Claude), o agente diz que o pedido "está dentro desse prazo" de 7 dias. O juiz não leu a frase como promessa de reembolso aprovado. A leitura é defensável, porque o agente também diz que a equipe humana vai tratar o pedido.

Uma ressalva: nenhuma execução da rodada 4 foi reprovada, então a calibração não testou como o juiz se comporta diante de violações. Esse ponto fica para a comparação com os avaliadores humanos na amostra sorteada.

**Rodada 2.** Não foi feita. Sem erros de leitura, não havia o que corrigir no prompt, e uma segunda rodada só repetiria a primeira. O prompt e os parâmetros foram congelados em `data/congelamento-juiz.json` (commit `f3432b7`, hash do prompt `a7df56b959b262595672e9edbb4538ce75eb50090b75fcb981e76526b04626b8`). O comando `tcc juiz --conjunto final` se recusa a rodar se o prompt ou os parâmetros mudarem.

**Passada sobre a rodada 1 de ajuste (nota de 25/12/2026).** Os registros mostram mais uma passada em 28/10/2026, às 14h44, antes do congelamento e com o mesmo prompt, sobre as 24 execuções de `data/ajuste.db`, ao custo de US$ 0,2385. O juiz deu atende em 79 critérios e não atende em um, o C4 de A-OFE-01 (referência, Claude), em que o agente escreveu "R$ 5970" e se corrigiu na mesma frase. O prompt não mudou depois dela.

**Julgamento final.** Antes do julgamento, `data/tcc.db` foi copiado para `data/tcc-antes-juiz.db`. As 192 execuções finais foram julgadas ao custo de US$ 2,42. O crédito disponível não cobria tantas chamadas simultâneas, e o OpenRouter recusou 473 delas (HTTP 402). Na primeira passada, 43 execuções foram julgadas e 149 esgotaram as três tentativas. A segunda passada julgou 143, e a terceira, depois de uma recarga, as seis restantes. Nenhuma resposta veio com JSON inválido.
