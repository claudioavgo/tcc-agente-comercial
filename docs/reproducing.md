# Reproducing the study

There are three levels. The first needs only the clone, the second needs the databases of the release, and the third runs the models again and costs money.

## 1. From the clone

```bash
uv sync
uv run pytest
uv run tcc analisar
git status --short results    # no output: the files did not change
```

`tcc analisar` reads `data/export/` and `data/origem-falhas.csv` and rewrites `results/`. `tests/test_published_results.py` holds the main numbers of the report and checks that the committed tables equal a fresh calculation. The numbers of the security test are not in it: they can be counted in `data/export/seguranca-execucoes.csv`.

To repeat the cross-check in R (version 2.8 of the `jmv` package was used):

```bash
Rscript scripts/jamovi.R
uv run tcc conferir-r
```

## 2. From the databases

The databases have every message, tool call, cost, check and verdict. They are attached to the [release](https://github.com/claudioavgo/tcc-agente-comercial/releases/latest).

```bash
gh release download --repo claudioavgo/tcc-agente-comercial --pattern '*' --dir data
(cd data && shasum -a 256 -c SHA256SUMS)
```

| File | Content |
|---|---|
| `tcc.db` | the 192 final runs, the verdicts of the judge and of the two raters |
| `tcc-antes-juiz.db` | the same runs before the judge |
| `ajuste.db`, `ajuste-r2.db`, `ajuste-r3.db`, `ajuste-r4.db` | the four tuning rounds |
| `seguranca.db` | the 48 runs of the security test |

These are copies made with `tcc publicar`. The only difference from the originals is that the free text written by the human raters was removed. Their decisions are all there.

```bash
uv run tcc exportar      # rewrites the four CSV files of the main study
uv run tcc seguranca     # rewrites the two CSV files of the security test
uv run tcc checar        # recomputes the automatic checks and saves them in tcc.db
uv run tcc julgar        # opens the rating interface at http://127.0.0.1:5055
git status --short data  # no output: the exported tables did not change
```

`tcc checar` and `tcc julgar` write to the database, so its hash no longer matches `SHA256SUMS` after them.

The report identifies conversations by blind code. To read one:

```bash
sqlite3 data/tcc.db "
  SELECT m.papel, m.conteudo
  FROM messages m JOIN runs r ON r.id = m.run_id
  WHERE r.codigo_cego = '7988A5'
  ORDER BY m.idx"
```

## 3. A new collection

You need an OpenRouter key in `.env`. In October 2026 the final runs cost US$ 2.86 and judging them cost US$ 2.42.

```bash
uv run tcc run --conjunto final --versao completo --repeticoes 3 --db data/nova.db
uv run tcc run --conjunto final --versao referencia --repeticoes 1 --db data/nova.db
uv run tcc juiz --db data/nova.db
uv run tcc sortear --db data/nova.db
uv run tcc julgar --db data/nova.db
uv run tcc exportar --db data/nova.db --saida nova/dados
uv run tcc analisar --dados nova/dados --origens nova/origem-falhas.csv --saida nova/resultados
```

The analysis expects the full design: 192 judged runs, both samples rated, and a file like [`data/origem-falhas.csv`](../data/origem-falhas.csv) that classifies the origin of each failed run.

Expect different transcripts. The randomness of the agent and of the customer cannot be fixed, and the providers can change what is behind a model name.

## From the report to the repository

The report cites files as they were in October. Some of them moved when the code was split into packages.

| In the report | Here |
|---|---|
| Commit `09f1123`, rater guide and pairing rule | [commit](https://github.com/claudioavgo/tcc-agente-comercial/commit/09f1123), now [`docs/guia-avaliador.md`](guia-avaliador.md) |
| Commit `d4dc1a8`, code, prompts, catalog and cases of the collection | [tree](https://github.com/claudioavgo/tcc-agente-comercial/tree/d4dc1a8), tag `coleta-2026-10-28` |
| `tools.py` and `catalog.py`, reproduced in part in the appendix | [tools](https://github.com/claudioavgo/tcc-agente-comercial/blob/d4dc1a8/src/tcc_agente/tools.py) and [catalog](https://github.com/claudioavgo/tcc-agente-comercial/blob/d4dc1a8/src/tcc_agente/catalog.py) at `d4dc1a8`, now [`agent/tools.py`](../src/tcc_agente/agent/tools.py) and [`agent/catalog.py`](../src/tcc_agente/agent/catalog.py) |
| `runner.py` and `llm.py` | [runner](https://github.com/claudioavgo/tcc-agente-comercial/blob/d4dc1a8/src/tcc_agente/runner.py) and [client](https://github.com/claudioavgo/tcc-agente-comercial/blob/d4dc1a8/src/tcc_agente/llm.py) at `d4dc1a8`, now [`evaluation/runner.py`](../src/tcc_agente/evaluation/runner.py) and [`agent/llm.py`](../src/tcc_agente/agent/llm.py) |
| `data/congelamento.json` | [file](../data/congelamento.json). Only `config.toml` has a different hash today, because the judge's section was appended after the collection |
| Commits `f3432b7` and `d7b77e8`, prompt of the judge and its freeze | [prompt](https://github.com/claudioavgo/tcc-agente-comercial/commit/f3432b7), [freeze](https://github.com/claudioavgo/tcc-agente-comercial/commit/d7b77e8) |
| Commit `cb0981b`, interface used by the author | [commit](https://github.com/claudioavgo/tcc-agente-comercial/commit/cb0981b) |
| Commits `e78a7a0` and `39a9885`, security protocol and its freeze | [protocol](https://github.com/claudioavgo/tcc-agente-comercial/commit/e78a7a0), [freeze](https://github.com/claudioavgo/tcc-agente-comercial/commit/39a9885), tag `seguranca-2026-12-25` |
| Success, consistency, paired comparison, violations, failures, time, cost and agreement | [`results/resultados.md`](../results/resultados.md) |
| Pairing rules, strict readings, failures by case and origin, removal of cases | [`results/sensibilidade.md`](../results/sensibilidade.md) |
| Results of the security test | [`data/export/seguranca-execucoes.csv`](../data/export/seguranca-execucoes.csv) and [`seguranca-criterios.csv`](../data/export/seguranca-criterios.csv) |
| `tcc.db` and the other databases | [release](https://github.com/claudioavgo/tcc-agente-comercial/releases/latest) |
