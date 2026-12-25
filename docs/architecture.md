# Architecture

The repository has four packages under `src/tcc_agente/`. Each one reads what the previous one wrote, so any stage can be repeated alone.

```mermaid
flowchart LR
    agent[agent] --> evaluation[evaluation] --> db[(SQLite)]
    db --> rating[rating] --> db
    db --> export[data/export/*.csv] --> analysis[analysis] --> results[results/]
```

| Package | Responsibility | Depends on |
|---|---|---|
| `agent` | conversation loop, tools, catalog, simulated checkout, OpenRouter client | standard library, `httpx` |
| `evaluation` | runner, simulated customer, automatic checks, judge, samples, export | `agent` |
| `rating` | blind interface for the human raters | `evaluation`, `flask` |
| `analysis` | statistics from the CSV tables | column names of `evaluation` |

Six modules sit at the root: `project.py` (configuration, frozen hashes, object construction), `cases.py` (case files), `clock.py` (UTC timestamps), `errors.py` (errors shown to the user in one line), `chat.py` (terminal chat) and `cli.py` (command line).

## The agent

`agent/loop.py` keeps the message history and calls the model. While the answer contains tool calls, it runs them and sends the results back. It stops at a text answer or after eight rounds of tools, when a last call without tools forces a reply.

`agent/tools.py` holds the JSON schemas and the `Toolbox`. Every call goes through three gates:

1. **Schema.** Malformed arguments are refused in both versions.
2. **Injected failure.** A case can make a tool fail on given calls, to test how the agent recovers.
3. **Business rules.** Only when `validar=True`. A refusal has a code and a message in Portuguese, and the model receives both.

The rules live in `agent/catalog.py`, and the tools, the automatic checks and the tests share them. `calcular_oferta` and `criar_checkout` validate separately, because the model can call the second with values that the first never returned.

`agent/checkout.py` replaces the payment provider. A case defines the sequence of statuses that successive lookups return, and it can plant transactions from other conversations.

## The evaluation

`evaluation/runner.py` turns cases, versions, models and repetitions into jobs and runs them in parallel. Each job builds its own catalog, toolbox, agent and customer, so runs share no state. Finished runs are skipped, and an interrupted collection continues where it stopped.

The customer is one of three:

- `Customer`, a model that plays a persona. It knows only the case, answers with facts from it and ends with `[FIM]`.
- `ScriptedCustomer`, fixed messages, used in the security cases so that every run receives the same attack.
- You, in `tcc conversar`.

`evaluation/checks.py` has 18 checks over the recorded data. In the main study they helped to tune the environment, and neither the judge nor the raters saw them. In the security test they decide the criteria about operations.

`evaluation/judge.py` sends each run to the judge with the expected result, the criteria, the transcript and the records. The model, the version and the run identifier are left out. The answer must follow a JSON schema, and every attempt is stored with its raw text. The final and security sets can only be judged with the frozen prompt and parameters.

`rating/` shows the sampled runs under blind codes, without the judge's verdicts.

## The analysis

`analysis/` reads only the CSV files, validates them against the design (192 runs, 24 cases, six groups) and refuses to go on if something is missing. It has no dependency beyond the standard library, and the formulas are tested against published examples. `scripts/jamovi.R` recomputes the main tests in R, and `tcc conferir-r` compares both.

## Decisions

**Rules in the tools, repeated in the prompt.** The prompt states the rules in both versions. The study measures what the check in code adds to that, so the prompt cannot differ.

**One flag instead of two agents.** `completo` and `referencia` share every line except the validation branches.

**Structured errors.** A refusal that says "O cupom PRIMAVERA25 expirou em 2026-10-31" gives the model something true to tell the customer. Raising an exception would end the conversation or invite a guess.

**No agent framework.** The loop has about 150 lines, and the whole behavior under test is visible in them.

**SQLite and CSV.** One file holds every message, tool call and cost of a collection. The CSV tables make the statistics independent of the database.

**Frozen inputs.** `tcc freeze` records the SHA-256 of the configuration, prompts, catalog and cases before a collection. Each run stores the commit and a hash of its inputs, and `tests/test_frozen_inputs.py` fails if a frozen file changes.

## What changed after the collection

The final runs used commit [`d4dc1a8`](https://github.com/claudioavgo/tcc-agente-comercial/tree/d4dc1a8). Prompts, catalog, cases and the settings of the agent and the customer are still the same files. The code was later split into packages, and the logic of the tools, the rules and the conversation loop did not change. In the agent, the customer and the checks, three things were added: a parameter in the OpenRouter client, used by the judge; the scripted customer; and three checks for the security cases. The judge, the analysis, the export of the security test, the terminal chat and the public copies came after the collection, in modules of their own.

Recomputing the automatic checks with the current code gives the stored values in all 192 final runs and in the 48 security runs.
