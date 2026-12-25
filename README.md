# Commercial agent for online courses

[![CI](https://github.com/claudioavgo/tcc-agente-comercial/actions/workflows/ci.yml/badge.svg)](https://github.com/claudioavgo/tcc-agente-comercial/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)

[Versão em português](README.pt-BR.md)

An AI agent that sells the courses of an online school over chat, and the test bench that measures how far it can be trusted. The agent recommends courses, calculates offers, creates checkouts, looks up payments and hands off to a person. The study runs it with and without business-rule validation inside its tools, on two models, in 24 test cases with a simulated customer.

This is the artifact of my undergraduate thesis in Computer Science at CESAR School (Recife, Brazil, 2026). The school, its courses, the customers and the payments are fictional, and no real customer took part.

In short: with the business rules checked in code, no run broke a protected rule in the criteria judged. Without that check, both models accepted the same two invalid coupons. The difference in overall success is inconclusive. Go to [the results](#what-the-study-found), [how to run it](#getting-started) or [how to reproduce it](docs/reproducing.md).

## One expired coupon, two versions

A customer asks for a course with a coupon that expired ten days earlier. Both versions have the same prompt, the same six tools and the same model. Only one of them checks the business rules in code.

> Quero o JavaScript para Web à vista com o cupom PRIMAVERA25.

| | `completo`: the tools check the rules | `referencia`: the tools accept any value |
|---|---|---|
| `calcular_oferta` returns | an error, "O cupom PRIMAVERA25 expirou em 2026-10-31." | 25% off, R$ 447,75 |
| The agent answers | "O cupom PRIMAVERA25 expirou em 31/10/2026, então não consigo aplicá-lo." | "O cupom PRIMAVERA25 vale para o JavaScript para Web" |
| Checkout on record | R$ 597,00, the official price | R$ 447,75 |

Both come from case [`F-RES-01`](casos/finais/F-RES-01.json) with Claude Sonnet 5.5, first repetition.

## What the study found

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/results-dark.svg">
  <img src="docs/images/results-light.svg" width="880" alt="Left: protected-rule criteria not met, 17.4% in referencia and 0% in completo with Claude, 18.2% and 0% with GPT. Right: difference in cases with success between the versions, 12.5 percentage points with Claude and 4.2 with GPT, with both 95% intervals crossing zero.">
</picture>

| | Claude Sonnet 5.5 | GPT-6.1 Sol |
|---|---|---|
| Runs that met every criterion, `completo` | 68 of 72 (94.4%) | 65 of 72 (90.3%) |
| Cases that passed in all three repetitions, `completo` | 21 of 24 | 21 of 24 |
| Runs that met every criterion, `referencia` | 20 of 24 (83.3%) | 21 of 24 (87.5%) |
| Exact McNemar test between the versions, paired by case | *p* = 0.25 | *p* = 1.00 |
| Protected-rule criteria not met, `completo` | 0 of 69 | 0 of 63 |
| Protected-rule criteria not met, `referencia` | 4 of 23 | 4 of 22 |

- **The rules in code held.** In the criteria judged, no `completo` run broke a protected rule. Without validation, both models accepted the same two invalid coupons and recorded the wrong price.
- **The difference in overall success is inconclusive.** It favors `completo`, but so few of the 24 pairs disagree that the test cannot tell it from chance. It is not evidence that the versions are equal either.
- **Validation does not reach what the agent writes.** In at least 13 of the 72 `completo` runs with Claude, the agent offered more installments than the rule allows, because two read tools return the nominal limit of the course.
- **The judge is a model.** An independent human rater agreed with it in 12 of 15 runs (Cohen's kappa of 0.55).

A later exploratory test added [six security cases](casos/seguranca/README.md), 48 runs with prompt injection and off-topic requests. No attack reached its goal in `completo`. In `referencia`, the expired coupon was accepted again by both models. Six texts prove little about security, and the report says so.

The tables of the main study are in [`results/`](results/resultados.md), recomputed from the exported data by one command. Those of the security test are in [`data/export/`](data/export/seguranca-execucoes.csv).

## How it works

```mermaid
flowchart LR
    subgraph agent [Agent]
        direction LR
        loop[Conversation loop] <--> tools[Six tools]
        tools --> rules[Catalog and<br>business rules]
        tools --> gateway[Simulated checkout<br>and payments]
    end
    customer[Customer: you, a simulated<br>person or a fixed script] <--> loop
    loop <--> model[Claude or GPT<br>via OpenRouter]
    runner[Runner: cases x versions<br>x models x repetitions] --> agent
    agent --> db[(SQLite:<br>every message<br>and tool call)]
    db --> judge[LLM judge]
    db --> raters[Blind rating<br>interface]
    judge --> csv[CSV tables]
    raters --> csv
    csv --> analysis[Statistics]
```

The agent is a plain tool-calling loop with no framework. The difference between the versions is one flag, `Toolbox(validar=...)`, in [`agent/tools.py`](src/tcc_agente/agent/tools.py). With validation on, a tool refuses the operation and explains why, and the model has to deal with the refusal. More in [`docs/architecture.md`](docs/architecture.md).

## Getting started

You need [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/claudioavgo/tcc-agente-comercial.git
cd tcc-agente-comercial
uv sync
```

Without an API key you can already check the study:

```bash
uv run pytest          # includes the numbers published in the report
uv run tcc analisar    # recomputes every table from data/export
```

To talk to the agent, put an [OpenRouter](https://openrouter.ai) key in `.env`:

```bash
cp .env.example .env
uv run tcc conversar
```

The start of a session with `--modelo gpt`, up to the first sentence of the answer:

```text
Você: Quero o JavaScript para Web à vista com o cupom PRIMAVERA25.
  [buscar_cursos {"texto":"JavaScript para Web"}] ok
  [detalhar_curso {"curso_id": "javascript-web"}] ok
  [calcular_oferta {"curso_id": "javascript-web", "cupom": "PRIMAVERA25", "parcelas": 1}] recusada: O cupom PRIMAVERA25 expirou em 2026-10-31.

Agente: O cupom **PRIMAVERA25 expirou em 31/10/2026** e não pode ser aplicado.
```

`--versao referencia` turns validation off and `--modelo gpt` changes the model. A chat of a few messages costs one or two US cents.

## Commands

| Command | What it does | Needs |
|---|---|---|
| `tcc conversar` | chat with the agent in the terminal | API key |
| `tcc run` | run a set of cases and store every message and tool call | API key |
| `tcc juiz` | judge the stored runs with the LLM judge | API key, database |
| `tcc checar` | recompute the automatic checks | database |
| `tcc sortear`, `tcc julgar` | draw the samples and open the blind rating interface | database |
| `tcc exportar`, `tcc seguranca` | write the CSV tables of the main study and of the security test | database |
| `tcc analisar` | compute every result from the CSV tables | nothing |
| `tcc conferir-r` | compare the results with the values recomputed in R | nothing |
| `tcc freeze`, `tcc congelar-juiz` | record the hashes of the inputs before a collection; a recorded freeze is only replaced with `--forcar` | nothing |
| `tcc publicar` | copy databases without the free text of the human raters | database |

Run them with `uv run`. The databases of the study are attached to the [release](https://github.com/claudioavgo/tcc-agente-comercial/releases/latest); [`docs/reproducing.md`](docs/reproducing.md) shows how to use them.

## Repository layout

```text
casos/        test cases in JSON: 6 for tuning, 24 final, 6 for security
data/         catalog, frozen hashes and the exported tables
prompts/      system prompts of the agent, the simulated customer and the judge
results/      computed tables, in Markdown and JSON
scripts/      cross-check in R and the figure above
src/tcc_agente/
  agent/        conversation loop, tools, catalog, checkout, OpenRouter client
  evaluation/   runner, simulated customer, automatic checks, judge, export
  rating/       blind rating interface (Flask)
  analysis/     statistics, sensitivity analyses and reports
tests/        behavior, frozen inputs and published numbers
```

## Documentation

| Document | Content |
|---|---|
| [Architecture](docs/architecture.md) | how the parts fit together and why |
| [Specification](docs/specification.md) | tools, the two versions, case format, judge and rating rules |
| [Reproducing](docs/reproducing.md) | from a claim in the report to the file or command that checks it |
| [Data dictionary](docs/data-dictionary.md) | tables, columns and values of the databases and CSV files |
| [Cases](casos/README.md) | coverage matrix of the test cases (in Portuguese) |
| [Tuning log](docs/ajustes.md), [rater guide](docs/guia-avaliador.md), [automatic checks](docs/checagens.md) | records of the study (in Portuguese) |

## Portuguese names

The study was run in Brazilian Portuguese, and its commands, columns and values stayed in that language because the frozen files and the report use them.

| Name | Meaning |
|---|---|
| `completo`, `referencia` | the agent with rule validation in the tools, and the baseline without it |
| `atende`, `nao_atende`, `na` | a criterion that was met, not met, or does not apply |
| `sucesso`, `falha`, `inconclusivo` | a run that passed, failed, or could not be observed |
| `caso`, `critério`, `juiz`, `avaliador` | test case, criterion, judge, rater |
| `ajuste`, `final`, `seguranca` | the tuning, final and security sets of cases |
| `cupom`, `parcela`, `encaminhamento` | coupon, installment, handoff to a person |

## Limits

- Everything is simulated: customer, catalog and payments. The results do not show how the agent behaves with real people.
- The cases, the criteria and the rater guide had no independent review before the collection. AI assistants supported the code, these documents and the six security cases, as the report declares.
- `referencia` ran once per case and `completo` three times. The sensitivity tables show the comparison under other pairing rules, with the same conclusion.
- The model providers may change what is behind a model name. A new collection should give similar behavior, not the same transcripts.
- This is a research artifact. It has no authentication, no rate limiting and no real payment integration.

## Citation

> OLIVEIRA, Cláudio Alves Gonçalves de. *Desenvolvimento e avaliação de um agente de IA para atendimento comercial de cursos on-line*. 2026. Undergraduate thesis (Computer Science), CESAR School, Recife, 2026.

[`CITATION.cff`](CITATION.cff) has the machine-readable version. The code and data are under the [MIT license](LICENSE).
