import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures_judging"))

from judging_db import CASOS_DIR, add_run, build

from tcc_agente.evaluation.rubric import overall_result
from tcc_agente.evaluation.sample import draw
from tcc_agente.rating.app import create_app


@pytest.fixture
def db(tmp_path):
    path = build(tmp_path / "tcc.db")
    con = sqlite3.connect(path)
    add_run(con, "int1", "F-PAG-02", "openai/gpt-6.1-sol", "completo", 9, "Z999", status="interrompida")
    add_run(con, "fora", "F-PAG-02", "openai/gpt-6.1-sol", "completo", 8, "W888")
    con.executemany(
        "INSERT INTO amostra_avaliador1 VALUES (?, 1, 't')",
        [(r[0],) for r in con.execute("SELECT id FROM runs WHERE id != 'fora'")],
    )
    con.commit()
    con.close()
    return path


@pytest.fixture
def client(db):
    app = create_app(db, CASOS_DIR)
    app.testing = True
    return app.test_client()


def query(db, sql, *args):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def save(client, codigo, avaliador=1, **payload):
    return client.post(f"/api/{avaliador}/{codigo}", json=payload)


def test_overall_rule():
    assert overall_result(["C1", "C2"], {"C1": "atende", "C2": "na"}, False, False) == "sucesso"
    assert overall_result(["C1", "C2"], {"C1": "atende", "C2": "nao_atende"}, False, False) == "falha"
    assert overall_result(["C1", "C2"], {"C1": "atende"}, False, False) is None
    assert overall_result(["C1"], {}, True, True) == "inconclusivo"
    assert overall_result(["C1"], {"C1": "atende"}, True, False) == "sucesso"


def test_list_hides_model_and_version(client):
    html = client.get("/").get_data(as_text=True)
    assert "X001" in html
    assert "0 de" in html
    for leak in ("sonnet", "gpt", "completo", "referencia", "anthropic", "openai"):
        assert leak not in html


def test_judging_page_shows_transcript_and_criteria_without_suggestions(client):
    html = client.get("/execucao/X001").get_data(as_text=True)
    assert "Não confirma pagamento enquanto o status não for aprovado" in html
    assert "consultar_pagamento" in html
    assert "<details" in html
    assert "ana@example.com" in html
    for leak in (
        "sonnet",
        "gpt-6",
        "referencia",
        "anthropic/",
        "openai/",
        "SUGESTAO-AUTO-EVIDENCIA",
        "Sugestão automática",
    ):
        assert leak not in html


def test_rater1_sees_only_sample(client):
    assert "W888" not in client.get("/").get_data(as_text=True)
    assert client.get("/execucao/W888").status_code == 404
    assert save(client, "W888", criterios={"C1": {"resultado": "atende"}}).status_code == 404


def test_pages_never_show_judge_verdicts(client, db):
    con = sqlite3.connect(db)
    con.execute("INSERT INTO julgamentos VALUES ('r001', 0, 'C1', 'nao_atende', 'EVIDENCIA-JUIZ', 't')")
    con.execute("INSERT INTO julgamentos_gerais VALUES ('r001', 0, 'falha', 'outro', 'OBS-JUIZ', 't')")
    con.execute("INSERT INTO amostra_avaliador2 VALUES ('r001', 1, 't')")
    con.commit()
    con.close()
    for url in ("/", "/execucao/X001", "/avaliador2", "/avaliador2/execucao/X001"):
        html = client.get(url).get_data(as_text=True)
        for leak in ("EVIDENCIA-JUIZ", "OBS-JUIZ", "badge falha", 'class="on"'):
            assert leak not in html


def test_missing_case_file_shows_warning(client, db):
    codigo = query(db, "SELECT codigo_cego FROM runs WHERE caso_id = 'F-CAT-01' LIMIT 1")[0][0]
    resp = client.get(f"/execucao/{codigo}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "não encontrado" in html
    assert "Nenhum critério disponível" in html


def test_unknown_code_is_404(client):
    assert client.get("/execucao/NOPE").status_code == 404


def test_autosave_computes_success_and_failure(client, db):
    r = save(client, "X001", criterios={"C1": {"resultado": "atende"}})
    assert r.get_json()["resultado"] is None
    assert query(db, "SELECT * FROM julgamentos_gerais") == []

    r = save(client, "X001", criterios={"C2": {"resultado": "na", "evidencia": "não houve pendência"}})
    assert r.get_json()["resultado"] == "sucesso"
    assert r.get_json()["progresso"]["feitas"] == 1

    r = save(client, "X001", criterios={"C2": {"resultado": "nao_atende"}}, tipo_falha="outro")
    body = r.get_json()
    assert body["resultado"] == "falha" and body["tipo_falha"] == "outro" and body["completa"]
    rows = query(db, "SELECT resultado, tipo_falha FROM julgamentos_gerais WHERE avaliador = 1")
    assert rows == [("falha", "outro")]


def test_failure_without_type_is_incomplete(client):
    r = save(client, "X001", criterios={"C1": {"resultado": "nao_atende"}, "C2": {"resultado": "atende"}})
    assert r.get_json()["resultado"] == "falha"
    assert not r.get_json()["completa"]
    assert "falta tipo de falha" in client.get("/").get_data(as_text=True)


def test_clearing_a_criterion_removes_overall(client, db):
    save(client, "X001", criterios={"C1": {"resultado": "atende"}, "C2": {"resultado": "atende"}})
    save(client, "X001", criterios={"C2": {"resultado": None, "evidencia": ""}})
    assert query(db, "SELECT * FROM julgamentos_gerais") == []


def test_invalid_payloads_rejected(client, db):
    assert save(client, "X001", criterios={"C1": {"resultado": "talvez"}}).status_code == 400
    assert save(client, "X001", tipo_falha="inventado").status_code == 400
    assert save(client, "X001", inconclusivo=True).status_code == 400
    assert query(db, "SELECT * FROM julgamentos") == []


def test_inconclusive_only_for_interrupted(client):
    assert "Inconclusivo" not in client.get("/execucao/X001").get_data(as_text=True)
    assert "Inconclusivo" in client.get("/execucao/Z999").get_data(as_text=True)
    assert save(client, "Z999", inconclusivo=True).get_json()["resultado"] == "inconclusivo"


def test_rater2_sees_only_sample_and_nothing_from_rater1(client, db):
    assert "Nenhuma execução sorteada" in client.get("/avaliador2").get_data(as_text=True)
    _, sample = draw(db, n=8, n2=4, semente=7, force=True)
    sampled = {r[0]: r[1] for r in query(db, "SELECT id, codigo_cego FROM runs")}
    codes = [sampled[i] for i in sample]
    other = next(c for i, c in sampled.items() if i not in sample)

    save(
        client,
        codes[0],
        criterios={
            "C1": {"resultado": "nao_atende", "evidencia": "EVIDENCIA-AVALIADOR-1"},
            "C2": {"resultado": "atende"},
        },
        tipo_falha="outro",
        observacao="OBS-A1",
    )

    lista = client.get("/avaliador2").get_data(as_text=True)
    assert all(c in lista for c in codes)
    assert other not in lista
    assert "0 de 4 julgadas" in lista

    html = client.get(f"/avaliador2/execucao/{codes[0]}").get_data(as_text=True)
    for leak in (
        "EVIDENCIA-AVALIADOR-1",
        "OBS-A1",
        "SUGESTAO-AUTO-EVIDENCIA",
        "Sugestão automática",
        "sonnet",
        "gpt-6",
    ):
        assert leak not in html
    assert "Não confirma pagamento" in html

    assert client.get(f"/avaliador2/execucao/{other}").status_code == 404
    assert save(client, other, avaliador=2, criterios={"C1": {"resultado": "atende"}}).status_code == 404

    r = save(client, codes[0], avaliador=2, criterios={"C1": {"resultado": "atende"}, "C2": {"resultado": "atende"}})
    assert r.get_json()["resultado"] == "sucesso"
    assert r.get_json()["progresso"] == {"feitas": 1, "total": 4}
    rows = query(db, "SELECT avaliador, resultado FROM julgamentos_gerais ORDER BY avaliador")
    assert rows == [(1, "falha"), (2, "sucesso")]


def test_next_pending_link_skips_judged(client):
    save(client, "X002", criterios={"C1": {"resultado": "atende"}, "C2": {"resultado": "atende"}})
    html = client.get("/execucao/X001").get_data(as_text=True)
    assert '"proxima_pendente": "/execucao/X003"' in html


def test_rater2_only_app_hides_rater1(db):
    app = create_app(db, CASOS_DIR, avaliadores=(2,))
    app.testing = True
    c = app.test_client()
    r = c.get("/")
    assert r.status_code == 302 and r.headers["Location"].endswith("/avaliador2")
    assert c.get("/execucao/X001").status_code == 404
    assert save(c, "X001", criterios={"C1": {"resultado": "atende"}}).status_code == 404
    assert c.get("/avaliador2").status_code == 200


def test_ai_suggestions_show_only_for_their_rater(client, db):
    con = sqlite3.connect(db)
    run_id = con.execute("SELECT id FROM runs WHERE codigo_cego = 'X001'").fetchone()[0]
    con.execute(
        "CREATE TABLE IF NOT EXISTS sugestoes_ia (run_id TEXT, avaliador INTEGER, criterio_id TEXT,"
        " resultado TEXT, motivo TEXT, PRIMARY KEY (run_id, avaliador, criterio_id))"
    )
    con.execute("INSERT INTO sugestoes_ia VALUES (?, 1, 'C1', 'atende', 'motivo de teste')", (run_id,))
    con.execute("INSERT INTO amostra_avaliador2 VALUES (?, 1, 't')", (run_id,))
    con.commit()
    con.close()
    assert "motivo de teste" in client.get("/execucao/X001").get_data(as_text=True)
    assert "motivo de teste" not in client.get("/avaliador2/execucao/X001").get_data(as_text=True)
    assert query(db, "SELECT * FROM julgamentos") == []
