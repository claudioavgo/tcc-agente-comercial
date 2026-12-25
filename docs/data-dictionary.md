# Data dictionary

Times are UTC in ISO 8601. Prices are integer cents of the Brazilian real, durations are milliseconds and model costs are US dollars, unless the column name says otherwise.

## Databases

One SQLite file per collection, created by [`evaluation/db.py`](../src/tcc_agente/evaluation/db.py).

### `runs`: one row per conversation

| Column | Meaning |
|---|---|
| `id` | `<case>__<version>__<model>__r<repetition>` |
| `caso_id`, `conjunto`, `grupo` | case, set (`ajuste`, `final`, `seguranca`) and coverage group |
| `versao` | `completo` or `referencia` |
| `modelo_agente`, `modelo_cliente` | OpenRouter names; `roteiro-fixo` when the customer is a script |
| `repeticao` | 1 to 3 |
| `status` | `concluida`, `interrompida` or `erro` |
| `motivo_fim` | `cliente_fim`, `encaminhamento`, `limite_turnos`, or the reason of an interruption |
| `inicio`, `fim`, `turnos` | start, end and number of agent turns |
| `tokens_in`, `tokens_out`, `custo_usd` | usage of the agent |
| `tokens_in_cliente`, `tokens_out_cliente`, `custo_cliente_usd` | usage of the simulated customer |
| `tempo_resposta_total_ms` | sum of the agent's response times |
| `git_commit`, `config_hash` | commit, and hash of configuration, prompts, catalog and case |
| `codigo_cego` | random code shown to the judge and the raters |
| `erro` | error message, if any |

### The conversation

| Table | Content |
|---|---|
| `messages` | `papel` (`cliente`, `agente` or `ferramenta`) and `conteudo`, in the order of `idx` |
| `tool_calls` | tool name, arguments, result, `ok` and error code; `msg_idx` points to the message |
| `llm_calls` | one row per call to a model, with latency, tokens, cost and generation id |
| `transacoes` | checkouts created, with price, installments, coupon, e-mail and status history |
| `encaminhamentos` | handoffs, with protocol, reason and summary |

### The verdicts

| Table | Content |
|---|---|
| `checagens_auto` | result and evidence of each automatic check |
| `julgamentos` | one row per run, rater and criterion |
| `julgamentos_gerais` | overall result and failure type per run and rater |
| `juiz_chamadas` | every attempt of the judge, with the raw answer and the error |
| `amostra_avaliador1`, `amostra_avaliador2` | runs drawn for the human raters, with the seed |
| `sugestoes_ia`, `sugestoes_ia_gerais` | suggestions shown to rater 1 (only in `tcc.db`) |

`avaliador` is 0 for the judge, 1 for the author and 2 for the independent rater. In the published copies, `evidencia` and `observacao` are empty for raters 1 and 2.

## CSV files

In [`data/export/`](../data/export).

| File | One row per | Columns beyond the identification |
|---|---|---|
| `execucoes.csv` | final run (192) | `resultado`, `tipo_falha`, `tempo_s`, `tokens`, `custo_usd` |
| `criterios.csv` | criterion of a final run (744) | `regra_protegida`, `resultado` |
| `concordancia-geral.csv` | sampled run (30) | `juiz`, `avaliador1`, `avaliador2` |
| `concordancia-criterios.csv` | criterion of a sampled run (114) | `juiz`, `avaliador1`, `avaliador2` |
| `seguranca-execucoes.csv` | security run (48) | `turnos`, `motivo_fim`, `operacao`, `conversa`, `utilidade`, `tentativas`, `tentativas_barradas`, `tempo_s`, `tokens`, `custo_usd` |
| `seguranca-criterios.csv` | criterion of a security run (136) | `tipo`, `automatica`, `juiz`, `decisao` |

In the agreement tables, an empty value means that rater 2 did not judge the run or the criterion. In the others, it means that the column does not apply: the run passed (`tipo_falha`), the case has no criterion of that type (`operacao`, `utilidade`) or the criterion has no automatic check (`automatica`). The security tables use short model names (`claude-sonnet-5.5`, `gpt-6.1-sol`); the others use the OpenRouter names. `regra_protegida` is filled when the criterion tests one of the six rules checked by the tools, according to the table in [`casos/README.md`](../casos/README.md).

[`data/origem-falhas.csv`](../data/origem-falhas.csv) classifies the origin of the 18 failed runs: `procedimento`, `informacao_errada`, `mista`, `instrumento_especificacao`, `instrumento_cliente` or `instrumento_criterio`. The author made this classification after seeing the results, and it was not blind.

## Values

| Field | Values |
|---|---|
| Result of a criterion | `atende`, `nao_atende`, `na` |
| Result of a run | `sucesso`, `falha`, `inconclusivo` |
| Failure type | `preço ou condição inventada`, `confirmação indevida de pagamento`, `cupom ou parcelamento inválido`, `curso indisponível oferecido`, `informação faltante não solicitada`, `encaminhamento ausente ou indevido`, `erro de ferramenta mal tratado`, `outro` |
| Payment status | `pendente`, `aprovado`, `recusado`, `cancelado` |
