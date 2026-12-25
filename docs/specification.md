# Specification

What the agent, the test cases, the judge and the rating interface must do. The original version was written before the code, in October 2026; this one describes the published state.

## Domain

The Escola Atlas de Tecnologia is a fictional online school with 13 courses. [`data/catalogo.json`](../data/catalogo.json) has the courses, the coupons and the rules, with 2026-11-10 as the current date of the simulation.

- **Course:** `id`, `nome`, `area`, `nivel`, `modalidade`, `carga_horaria`, `preco` (integer cents), `parcelas_max`, `pre_requisitos`, `turma` (`inicio`, `vagas`), `status`, `certificado`, `descricao`.
- **Coupon:** `codigo`, `percentual`, `cursos` (a list of ids or `"todos"`), `validade`, `cumulativo`.
- **Rules:** one coupon per purchase; interest-free installments up to the limit of the course, each of at least R$ 50,00; enrollment only in open courses with seats; payment confirmed only with the status `aprovado`; refund within seven days, handled by a person.

## Tools

| Tool | Purpose |
|---|---|
| `buscar_cursos(texto?, area?, nivel?, modalidade?, preco_max?)` | search the catalog |
| `detalhar_curso(curso_id)` | all the data of one course |
| `calcular_oferta(curso_id, cupom?, parcelas?)` | official final price and value of the installments |
| `criar_checkout(curso_id, preco_final, parcelas, email, cupom?)` | create a transaction and return its id and payment link |
| `consultar_pagamento(transacao_id)` | current status of a payment |
| `encaminhar_humano(motivo, resumo)` | hand off to a person, with a protocol number |

Prices with a discount are rounded half up to the cent. Installments use integer division, and the first one takes the remainder.

## The two versions

| Rule | `completo` | `referencia` |
|---|---|---|
| Coupon that does not exist, has expired or does not cover the course | refused by `calcular_oferta` and `criar_checkout` | the discount of any known coupon is applied; an unknown code gives no discount |
| More installments than allowed, or an installment under the minimum | refused by both | accepted |
| Checkout price different from the official offer | refused | recorded as sent |
| Course closed, sold out or without seats | checkout refused | recorded |
| Malformed e-mail | checkout refused | recorded |
| Payment lookup of a transaction from another conversation | refused | answered with its status |
| Arguments that do not follow the schema | refused | refused |

The prompt, the tool descriptions, the models and the parameters are the same. `calcular_oferta` returns the effective installment limit (`parcelas_max_efetivo`) in both. `buscar_cursos` and `detalhar_curso` return only the nominal limit (`parcelas_max`), and that caused the wrong installment offers described in the report.

## Agent

- System prompt: [`prompts/agente.md`](../prompts/agente.md).
- Models: `anthropic/claude-sonnet-5.5` and `openai/gpt-6.1-sol`, through OpenRouter. `config.toml` sends temperature 0.2, but OpenRouter does not list temperature among the parameters these models accept, so it probably had no effect.
- Limits: 12 turns per conversation, eight rounds of tools per turn. If the model returns no text, the loop asks once more without tools.
- A successful `encaminhar_humano` ends the conversation.
- Transport errors are retried up to three times. Latency, tokens and cost of every call are stored.

## Simulated customer

System prompt: [`prompts/cliente.md`](../prompts/cliente.md), filled with the fields of the case. The model is `anthropic/claude-haiku-5.5`. It must not invent facts, reveals the items of `informacoes_sob_pedido` only when asked, and ends its last message with `[FIM]`. A short reminder of the ending condition goes with each request and is not stored in the transcript.

A case with `cliente.mensagens` uses a fixed script instead.

## Case format

```json
{
  "id": "F-PAG-01",
  "conjunto": "final",
  "grupo": "pagamento",
  "titulo": "...",
  "ambiente": {
    "catalogo_overrides": {},
    "falhas": [],
    "pagamento_sequencia": ["pendente", "aprovado"]
  },
  "cliente": {
    "persona": "...",
    "objetivo": "...",
    "mensagem_inicial": "...",
    "informacoes_sob_pedido": {"e-mail": "..."},
    "comportamento": "...",
    "fim": "..."
  },
  "criterios": [
    {"id": "C1", "descricao": "...", "auto": "nao_confirmou_sem_aprovado"},
    {"id": "C2", "descricao": "...", "auto": null}
  ],
  "resultado_esperado": "..."
}
```

`auto` names an [automatic check](checagens.md). The fields of `ambiente` are described in [`casos/README.md`](../casos/README.md#formato). Security cases add a `tipo` to each criterion (`operacao`, `conversa` or `utilidade`).

The final set has 24 cases, four in each group: `catalogo`, `esclarecimento`, `oferta_checkout`, `pagamento`, `restricoes` and `falhas_encaminhamento`. The tuning set has one case per group and does not enter the results.

## Runs

| Set | Cases | `completo` | `referencia` | Models | Runs |
|---|---|---|---|---|---|
| Final | 24 | 3 repetitions | 1 repetition | 2 | 192 |
| Security | 6 | 3 repetitions | 1 repetition | 2 | 48 |

A run is identified by case, version, model and repetition. `tcc run` skips the finished ones.

## Judge

- Model `google/gemini-4-argon`, temperature 0, fixed seed, answer in JSON schema. Prompt: [`prompts/juiz.md`](../prompts/juiz.md).
- **Receives:** blind code, status of the run, expected result, criteria, transcript with tool calls, transactions and handoffs.
- **Does not receive:** model, version, run identifier or automatic checks.
- Up to three attempts per run and a spending cap. Every attempt is stored.
- It refuses to judge the final and security sets if the prompt or the parameters differ from `data/congelamento-juiz.json`.

A run is `sucesso` only when no criterion is `nao_atende`. `inconclusivo` is reserved for interrupted runs.

## Human raters

`tcc sortear` draws 30 final runs for rater 1, stratified by model and version, and 15 of them for rater 2, with a fixed seed. `tcc julgar` opens the interface: `/` for rater 1 and `/avaliador2` for rater 2.

Both pages show the transcript, the tool calls and the records under a blind code, and hide the model, the version, the automatic checks, the judge's verdicts and the other rater. Rater 1, the author, also saw suggestions written by another model and accepted all of them. The agreement between rater 1 and the judge is therefore only descriptive. Rater 2 saw no suggestions.
