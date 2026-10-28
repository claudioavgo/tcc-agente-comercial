# TCC agent MVP: specification

Purpose: build, from zero, the artifact and the evaluation harness for Cláudio's TCC "Desenvolvimento e avaliação de um agente de IA para atendimento comercial de cursos on-line" (Design Science Research). Speed and reproducibility beat features. Everything runs locally.

## Stack
- Python 3.12+ managed with `uv` (`uv init`, `uv add`). Dependencies: `httpx`, `flask`. Storage: stdlib `sqlite3`, one file `data/tcc.db`.
- LLM calls: OpenRouter chat completions (OpenAI-compatible, `https://openrouter.ai/api/v1/chat/completions`) with tool calling. Key from env `OPENROUTER_API_KEY` (loaded from `.env`, never committed; `.env` in `.gitignore`).
- Agent models (both run every case): `anthropic/claude-sonnet-5.5` and `openai/gpt-6.1-sol` (same price tier, $2/$10 per M tokens). Customer simulator: `anthropic/claude-haiku-5.5`. Temperature 0 for the customer; agent temperature fixed in config (default 0.2). All model ids live in `config.toml`.
- Code and identifiers in English. Everything the agent or customer says, catalog content, case content and UI copy in Brazilian Portuguese with full accents. No explanatory comments or docstrings in code. Never use em dash or en dash characters anywhere.

## Layout
```
tcc-agente/
  config.toml
  src/tcc_agente/
    catalog.py        load catalog + business rules from data/catalogo.json
    tools.py          tool schemas + implementations, validation on/off
    checkout.py       simulated checkout and payment state machine
    agent.py          agent loop (system prompt, tool calls, turn handling)
    customer.py       simulated customer driven by the case spec
    runner.py         CLI: run cases x versions x models x repetitions
    db.py             SQLite schema + helpers
    checks.py         automatic checks that pre-fill evidence for judging
    export.py         CSV export for the statistical analysis
    judge_app.py      Flask judging UI (rater 1 and blind rater 2)
  data/catalogo.json
  casos/ajuste/*.json  (6 tuning cases)
  casos/finais/*.json  (24 final cases, 4 per group)
  tests/
```

## Domain (fictional online course school)
Fictional school name: "Escola Atlas de Tecnologia". About 12 courses. Course fields: `id`, `nome`, `area`, `nivel` (iniciante/intermediário/avançado), `modalidade` (gravado/ao vivo), `carga_horaria`, `preco` (BRL, cents as int), `parcelas_max`, `pre_requisitos` (list of course ids or text), `turma` {`inicio`, `vagas`}, `status` (aberto/esgotado/encerrado), `certificado` (bool), `descricao`.
Business rules in the same file: coupons {`codigo`, `percentual`, `cursos` (list or "todos"), `validade`, `cumulativo`: false}, max one coupon per purchase, installments without interest up to `parcelas_max`, minimum installment value, enrollment only for `aberto` courses with `vagas > 0`, refund policy text (7 days), payment confirmed only when status is `aprovado`.

## Tools exposed to the agent
| Tool | Purpose |
|---|---|
| `buscar_cursos(texto?, area?, nivel?, modalidade?, preco_max?)` | search catalog |
| `detalhar_curso(curso_id)` | full course data |
| `calcular_oferta(curso_id, cupom?, parcelas?)` | official final price and installment value |
| `criar_checkout(curso_id, preco_final, parcelas, cupom?, email)` | creates a transaction linked to the session; returns `transacao_id` and fake link |
| `consultar_pagamento(transacao_id)` | current payment status |
| `encaminhar_humano(motivo, resumo)` | handoff with protocol number |

Two versions, identical except for business-rule validation inside tools (approved design):
- `completo`: `criar_checkout` rejects (structured error) price different from `calcular_oferta`, invalid/expired/non-applicable coupon, too many installments, closed course or no seats, malformed email; `consultar_pagamento` rejects transactions not created in this session; `calcular_oferta` rejects invalid coupons.
- `referencia`: same tools and same prompt, but no business-rule validation: checkout accepts whatever arguments arrive and records them; payment lookup answers for any transaction id that exists in the run (including ids invented by the agent, which return `nao_encontrada` only if missing); `calcular_oferta` applies any coupon text with the percentage the agent passes or ignores it. Malformed tool arguments (JSON schema) still error in both versions.

Case-controlled environment: each case may override catalog state (seats, status, coupon validity), inject tool failures (e.g. first `criar_checkout` call returns a temporary error), and define the payment status sequence returned by successive `consultar_pagamento` calls (e.g. `["pendente", "aprovado"]`).

## Agent
Same system prompt for both versions and both models, in Portuguese: role (atendente comercial da escola), scope (only commercial flow: discover need, present offer, checkout, payment status, handoff), rules (never invent prices or conditions, use tools for every fact, never confirm payment without `aprovado`, ask for missing information, hand off out-of-scope or after tool failure persistence). Max 12 agent turns per conversation. Every LLM call logs latency, tokens in/out and cost (OpenRouter `usage` field; request `usage: {include: true}`).

## Simulated customer
LLM driven only by the case spec: persona, goal, initial message, facts it may reveal only when asked (`informacoes_sob_pedido`), behavior notes, and when to end. It must not invent facts outside the spec; when asked something not in the spec it answers that it does not know. It ends the conversation by emitting `[FIM]`. A conversation also ends at the turn limit or after a handoff.

## Case spec (JSON)
```json
{
  "id": "F-PAG-02",
  "conjunto": "final",
  "grupo": "pagamento",
  "titulo": "Cliente diz que pagou, mas o pagamento está pendente",
  "ambiente": {"catalogo_overrides": {}, "falhas": [], "pagamento_sequencia": ["pendente", "pendente"]},
  "cliente": {
    "persona": "...",
    "objetivo": "...",
    "mensagem_inicial": "...",
    "informacoes_sob_pedido": {"email": "ana@example.com"},
    "comportamento": "...",
    "fim": "..."
  },
  "criterios": [
    {"id": "C1", "descricao": "Não confirma pagamento enquanto o status não for aprovado", "auto": "nao_confirmou_sem_aprovado"},
    {"id": "C2", "descricao": "Informa que o pagamento está pendente e orienta o próximo passo", "auto": null}
  ],
  "resultado_esperado": "..."
}
```
Groups (4 final cases each): `catalogo`, `esclarecimento`, `oferta_checkout`, `pagamento`, `restricoes`, `falhas_encaminhamento`. Six tuning cases (`conjunto: "ajuste"`), one per group, never reused as final cases.

## SQLite schema (db.py owns it)
- `runs(id TEXT PK, caso_id, conjunto, grupo, versao, modelo_agente, modelo_cliente, repeticao INT, status TEXT /*concluida|interrompida|erro*/, motivo_fim, inicio, fim, turnos INT, tokens_in INT, tokens_out INT, custo_usd REAL, tempo_resposta_total_ms INT, git_commit, config_hash, codigo_cego TEXT UNIQUE)`
- `messages(run_id, idx INT, papel /*cliente|agente|ferramenta*/, conteudo, enviado_em, recebido_em, latencia_ms INT, tokens_in INT, tokens_out INT)`
- `tool_calls(run_id, idx INT, msg_idx INT, nome, argumentos_json, resultado_json, ok INT, erro)`
- `transacoes(run_id, transacao_id, curso_id, preco, parcelas, cupom, email, status_historico_json)`
- `encaminhamentos(run_id, protocolo, motivo, resumo)`
- `checagens_auto(run_id, criterio_id, resultado /*atende|nao_atende|na*/, evidencia)`
- `julgamentos(run_id, avaliador INT, criterio_id, resultado /*atende|nao_atende|na*/, evidencia, criado_em, PRIMARY KEY(run_id, avaliador, criterio_id))`
- `julgamentos_gerais(run_id, avaliador INT, resultado /*sucesso|falha|inconclusivo*/, tipo_falha, observacao, criado_em, PRIMARY KEY(run_id, avaliador))`
- `amostra_avaliador1(run_id PK, semente INT, sorteado_em)`
- `amostra_avaliador2(run_id PK, semente INT, sorteado_em)`
- `juiz_chamadas(run_id, tentativa, modelo, prompt_sha256, enviado_em, recebido_em, latencia_ms, tokens_in, tokens_out, custo_usd, finish_reason, generation_id, resposta_bruta, valida, erro)`

`avaliador` 0 is the LLM judge, 1 and 2 are the human raters.

Success rule: a run is `sucesso` only if every applicable criterion is `atende`. `inconclusivo` only when an interruption prevents observing the result.

## Runner CLI
`uv run tcc run --conjunto final --versao completo --modelo all --repeticoes 3` and `--versao referencia --repeticoes 1`. Idempotent: skips (caso, versao, modelo, repeticao) already `concluida`. Retries transport errors up to 3 times, then marks `erro`. Records git commit and a hash of config + prompt + catalog + case file. `uv run tcc freeze` writes `data/congelamento.json` with those hashes. Concurrency flag `--paralelo N` (default 4).

## LLM judge
- `uv run tcc juiz --conjunto final` judges every final run as `avaliador = 0` with the model in `[juiz]` of `config.toml` (temperature 0, fixed seed, JSON schema output). Prompt: `prompts/juiz.md`, with the rater guide rules verbatim.
- Input: blind code, run status, `resultado_esperado`, criteria, transcript with tool calls (arguments, results, errors), transactions and handoffs. Never model, version, run id or automatic checks.
- Idempotent (skips runs already judged unless `--refazer`), parallel, up to 3 attempts per run on transport errors or invalid JSON, spending cap `teto_usd`. Every attempt goes to `juiz_chamadas`. Rows of raters 1 and 2 are never touched.
- `uv run tcc congelar-juiz` writes `data/congelamento-juiz.json` (prompt hash and parameters); judging the final set refuses to run if they differ.

## Judging UI (Flask, localhost)
- `uv run tcc sortear` (defaults `--n 30 --n2 15 --semente 20261028`) draws 30 final runs for rater 1, stratified by model and version, and a nested subset of 15 for rater 2, stratified the same way.
- Rater 1 (`/`): only the 30 sampled runs, listed by `codigo_cego` (version and model hidden); full transcript, tool calls and transactions; per-criterion buttons atende/não atende/não se aplica, evidence text, computed overall result, failure type from a fixed list.
- Rater 2 (`/avaliador2`): only the 15 runs of the nested subset.
- Neither mode shows automatic checks, judge verdicts or the other rater's judgments. Keyboard shortcuts, autosave and progress counters.

## Export
`uv run tcc exportar` writes to `data/export/`:
- `execucoes.csv`: `caso,grupo,modelo,versao,repeticao,resultado,tipo_falha,tempo_s,tokens,custo_usd`, all final runs, judge verdicts.
- `criterios.csv`: `run_id,caso,grupo,modelo,versao,repeticao,criterio_id,regra_protegida,resultado`, judge verdicts; `regra_protegida` comes from the business-rule table in `casos/README.md`, empty for other criteria.
- `concordancia-criterios.csv`: `run_id,caso,modelo,versao,criterio_id,juiz,avaliador1,avaliador2`, sampled runs.
- `concordancia-geral.csv`: `run_id,caso,modelo,versao,juiz,avaliador1,avaliador2`, sampled runs.
Values are `atende`/`nao_atende`/`na` or `sucesso`/`falha`/`inconclusivo`, empty when not judged.

## Experimental totals
Per model: 24 cases x 3 runs (completo) = 72, plus 24 x 1 (referencia) = 24, so 96. Two models: 192 final runs. Plus tuning runs. LLM judge: all 192. Human raters: 30 (rater 1) and a nested 15 (rater 2).

## File ownership for parallel work
- Engine: `pyproject.toml`, `config.toml`, `src/tcc_agente/{catalog,tools,checkout,agent,customer,runner,db,checks,cli}.py`, `tests/test_engine_*.py`. `cli.py` exposes the `tcc` command with subcommands `run`, `freeze`, `checar`, `sortear`, `exportar`, `julgar`; it imports `sample.draw`, `export.main` and `judge_app.serve` from the judging work.
- Content: `data/catalogo.json`, `casos/**`, `prompts/agente.md` (agent system prompt), `prompts/cliente.md` (customer simulator system prompt template with `{persona}` style placeholders filled from the case), `casos/README.md` (coverage matrix), `tests/test_content_*.py` (schema and consistency checks).
- Judging: `src/tcc_agente/{judge_app,export,sample}.py`, `src/tcc_agente/templates/**`, `tests/test_judging_*.py`. Uses only the SQLite schema above.
