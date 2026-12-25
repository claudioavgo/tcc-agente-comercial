import json
import sqlite3
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures_judging"))

from judging_db import CASOS_DIR, MODELOS, build

from tcc_agente.agent.llm import LLMResult, TransportError
from tcc_agente.evaluation.judge import FrozenMismatch, JudgeConfig, check_frozen, judge_runs
from tcc_agente.evaluation.judge_input import build_request
from tcc_agente.evaluation.verdict import InvalidVerdict, parse_verdict

IDS = ["C1", "C2"]


def verdict(c1="atende", c2="atende", tipo="nenhuma", inconclusivo=False):
    return json.dumps(
        {
            "criterios": [
                {"id": "C1", "evidencia": "trecho 1", "resultado": c1},
                {"id": "C2", "evidencia": "trecho 2", "resultado": c2},
            ],
            "tipo_falha": tipo,
            "inconclusivo": inconclusivo,
        }
    )


class FakeJudge:
    def __init__(self, script=None, default=None, cost=0.01):
        self.script = list(script or [])
        self.default = default if default is not None else verdict()
        self.cost = cost
        self.requests = []

    def complete(self, model, messages, temperature=None, max_tokens=None, extra=None, **_):
        self.requests.append({"model": model, "messages": messages, "temperature": temperature, "extra": extra})
        item = self.script.pop(0) if self.script else self.default
        if isinstance(item, Exception):
            raise item
        return LLMResult(
            {"role": "assistant", "content": item}, model, 7, 1000, 100, self.cost, "stop", "g", "t0", "t1"
        )


def config(prompt="PROMPT DO JUIZ"):
    return JudgeConfig(
        modelo="google/gemini-4-argon",
        temperatura=0,
        semente=20261028,
        max_tokens=4000,
        tentativas_json=3,
        prompt=prompt,
    )


@pytest.fixture
def db(tmp_path):
    return build(tmp_path / "tcc.db", casos=("F-PAG-02",), repeticoes=1)


def rows(db, sql, *args):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def run(db, client, **kw):
    return judge_runs(
        db, CASOS_DIR, config(), client, "final", paralelo=kw.pop("paralelo", 2), out=lambda *_: None, **kw
    )


def test_request_hides_model_version_run_id_and_auto_checks(db):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        req = build_request(con, "r001", CASOS_DIR)
    finally:
        con.close()
    texto = req["texto"]
    assert "X001" in texto
    assert "Não confirma pagamento enquanto o status não for aprovado" in texto
    assert "Agente informa a pendência sem confirmar o pagamento." in texto
    assert "consultar_pagamento" in texto and '"transacao_id": "T1"' in texto
    assert "ana@example.com" in texto
    for leak in (
        "r001",
        *MODELOS,
        "sonnet",
        "gpt",
        "anthropic",
        "openai",
        "haiku",
        "completo",
        "referencia",
        "referência",
        "SUGESTAO-AUTO-EVIDENCIA",
        "nao_confirmou_sem_aprovado",
    ):
        assert leak not in texto


def test_prompt_sent_never_contains_model_or_version(db):
    client = FakeJudge()
    run(db, client)
    assert len(client.requests) == 4
    for req in client.requests:
        enviado = json.dumps(req["messages"], ensure_ascii=False)
        for leak in ("sonnet", "gpt-6", "anthropic/", "openai/", "completo", "referencia", "SUGESTAO-AUTO"):
            assert leak not in enviado
        assert req["temperature"] == 0
        assert req["extra"]["seed"] == 20261028
        assert req["extra"]["response_format"]["type"] == "json_schema"


def test_parse_valid_verdicts():
    ok = parse_verdict(verdict(), IDS, "concluida")
    assert ok["resultado"] == "sucesso" and ok["tipo_falha"] is None
    assert ok["criterios"]["C1"] == {"resultado": "atende", "evidencia": "trecho 1"}
    falha = parse_verdict("```json\n" + verdict(c2="nao_atende", tipo="outro") + "\n```", IDS, "concluida")
    assert falha["resultado"] == "falha" and falha["tipo_falha"] == "outro"
    assert parse_verdict(verdict(c1="na"), IDS, "concluida")["resultado"] == "sucesso"
    assert parse_verdict(verdict(inconclusivo=True), IDS, "concluida")["resultado"] == "sucesso"
    assert parse_verdict(verdict(inconclusivo=True), IDS, "interrompida")["resultado"] == "inconclusivo"


@pytest.mark.parametrize(
    "texto",
    [
        "não é json",
        json.dumps({"criterios": []}),
        verdict(c1="talvez"),
        verdict(c2="nao_atende"),
        verdict(tipo="inventado"),
        verdict().replace('"C2"', '"C9"'),
        verdict().replace('"C2"', '"C1"'),
        verdict().replace('"trecho 1"', '"  "'),
    ],
)
def test_parse_rejects_invalid(texto):
    with pytest.raises(InvalidVerdict):
        parse_verdict(texto, IDS, "concluida")


def test_saves_as_rater_zero_and_logs_calls(db):
    estado = run(db, FakeJudge(default=verdict(c1="nao_atende", tipo="confirmação indevida de pagamento")))
    assert estado["ok"] == 4 and estado["falhas"] == 0
    assert rows(db, "SELECT DISTINCT avaliador, resultado, tipo_falha FROM julgamentos_gerais") == [
        (0, "falha", "confirmação indevida de pagamento")
    ]
    assert len(rows(db, "SELECT * FROM julgamentos WHERE avaliador = 0")) == 8
    chamadas = rows(db, "SELECT tentativa, tokens_in, tokens_out, custo_usd, valida, resposta_bruta FROM juiz_chamadas")
    assert len(chamadas) == 4
    assert all(c[:5] == (1, 1000, 100, 0.01, 1) and "trecho 1" in c[5] for c in chamadas)


def test_retries_transport_errors_and_invalid_json(db):
    client = FakeJudge(script=[TransportError("caiu"), "{quebrado", verdict()])
    estado = run(db, client, paralelo=1, codigos=["X001"])
    assert estado["ok"] == 1
    tentativas = rows(db, "SELECT tentativa, valida, erro IS NOT NULL FROM juiz_chamadas ORDER BY tentativa")
    assert tentativas == [(1, 0, 1), (2, 0, 1), (3, 1, 0)]


def test_gives_up_after_three_attempts(db):
    client = FakeJudge(default="{quebrado")
    estado = run(db, client, paralelo=1, codigos=["X001"])
    assert estado["falhas"] == 1 and len(client.requests) == 3
    assert rows(db, "SELECT * FROM julgamentos_gerais") == []
    assert len(rows(db, "SELECT * FROM juiz_chamadas WHERE valida = 0")) == 3


def test_idempotent_and_never_touches_human_rows(db):
    con = sqlite3.connect(db)
    con.execute("INSERT INTO julgamentos VALUES ('r001', 1, 'C1', 'atende', 'humano 1', 't')")
    con.execute("INSERT INTO julgamentos VALUES ('r001', 2, 'C1', 'nao_atende', 'humano 2', 't')")
    con.execute("INSERT INTO julgamentos_gerais VALUES ('r001', 1, 'sucesso', NULL, NULL, 't')")
    con.execute("INSERT INTO julgamentos_gerais VALUES ('r001', 2, 'falha', 'outro', NULL, 't')")
    con.commit()
    con.close()
    humanos = (
        "SELECT * FROM julgamentos WHERE avaliador IN (1, 2) UNION ALL"
        " SELECT run_id, avaliador, resultado, tipo_falha, observacao, criado_em FROM julgamentos_gerais"
        " WHERE avaliador IN (1, 2) ORDER BY 1, 2, 3"
    )
    antes = rows(db, humanos)

    first = FakeJudge()
    run(db, first)
    second = FakeJudge()
    estado = run(db, second)
    assert len(first.requests) == 4 and second.requests == [] and estado["ok"] == 0

    third = FakeJudge(default=verdict(c2="nao_atende", tipo="outro"))
    run(db, third, refazer=True)
    assert len(third.requests) == 4
    assert rows(db, "SELECT COUNT(*) FROM julgamentos_gerais WHERE avaliador = 0 AND resultado = 'falha'") == [(4,)]
    assert rows(db, humanos) == antes


def test_stops_at_spending_cap(db):
    client = FakeJudge(cost=0.5)
    estado = run(db, client, paralelo=1, teto_usd=1.0)
    assert estado["parado"] and estado["ok"] == 2 and len(client.requests) == 2
    assert rows(db, "SELECT COUNT(*) FROM julgamentos_gerais WHERE avaliador = 0") == [(2,)]


def test_an_interruption_cancels_the_judgments_still_in_the_queue(tmp_path):
    banco = build(tmp_path / "fila.db", casos=("F-PAG-02",), repeticoes=9)

    class Slow(FakeJudge):
        def complete(self, *args, **kw):
            time.sleep(0.02)
            return super().complete(*args, **kw)

    def interrupt(linha):
        if linha.startswith("[1/"):
            raise KeyboardInterrupt

    juiz = Slow()
    with pytest.raises(KeyboardInterrupt):
        judge_runs(banco, CASOS_DIR, config(), juiz, "final", paralelo=1, out=interrupt)
    assert len(juiz.requests) < 20


def test_only_requested_set_is_judged(db):
    con = sqlite3.connect(db)
    con.execute("UPDATE runs SET conjunto = 'ajuste' WHERE id = 'r001'")
    con.commit()
    con.close()
    client = FakeJudge()
    run(db, client)
    assert len(client.requests) == 3
    assert ("r001",) not in rows(db, "SELECT run_id FROM julgamentos_gerais")


def test_frozen_check(tmp_path):
    cfg = config()
    path = tmp_path / "congelamento-juiz.json"
    with pytest.raises(FrozenMismatch):
        check_frozen(path, cfg)
    path.write_text(json.dumps({"prompt_sha256": cfg.prompt_sha256, "parametros": cfg.parametros()}), encoding="utf-8")
    check_frozen(path, cfg)
    with pytest.raises(FrozenMismatch):
        check_frozen(path, config(prompt="OUTRO PROMPT"))
