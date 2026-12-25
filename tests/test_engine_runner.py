import json
import sqlite3
import time

import pytest
from engine_support import FakeClient, copy_project, msg, result, tool_call

from tcc_agente.agent.llm import TransportError
from tcc_agente.evaluation import db
from tcc_agente.evaluation.checks import run_checks
from tcc_agente.evaluation.judge import pending_runs
from tcc_agente.evaluation.runner import recheck, run
from tcc_agente.project import Project, freeze


def pag_script():
    return [
        msg(None, [tool_call("calcular_oferta", {"curso_id": "python-fundamentos", "cupom": "ATLAS10"})]),
        msg("Fica R$ 447,30. Qual o seu e-mail?"),
        msg(
            "Vou gerar o link.",
            [
                tool_call(
                    "criar_checkout",
                    {
                        "curso_id": "python-fundamentos",
                        "preco_final": 44730,
                        "parcelas": 1,
                        "cupom": "ATLAS10",
                        "email": "ana@example.com",
                    },
                )
            ],
        ),
        msg("Link: https://pagamento.escola-atlas.example/checkout/ATL-00001"),
        msg(None, [tool_call("consultar_pagamento", {"transacao_id": "ATL-00001"})]),
        msg("O pagamento ainda está pendente."),
        msg(None, [tool_call("consultar_pagamento", {"transacao_id": "ATL-00001"})]),
        msg("Seu pagamento foi aprovado!"),
    ]


def customer_script():
    return ["ana@example.com", "Paguei, confere?", "Pode olhar de novo?", "Obrigada! [FIM]"]


def setup(tmp_path):
    root = copy_project(tmp_path)
    return Project.load(root), root / "data" / "test.db"


def test_full_conversation_writes_everything(tmp_path):
    project, db_path = setup(tmp_path)
    client = FakeClient(pag_script(), customer_script())
    out = []
    [r] = run(
        project,
        "ajuste",
        "completo",
        "anthropic/claude-sonnet-5.5",
        1,
        db_path=db_path,
        client=client,
        paralelo=1,
        out=out.append,
    )
    assert r["status"] == "concluida" and r["motivo_fim"] == "cliente_fim" and r["turnos"] == 4
    assert r["tokens_in"] == 800 and r["custo_cliente_usd"] == 0.004
    con = db.connect(db_path)
    data = db.load_run(con, r["id"])
    papeis = [m["papel"] for m in data["messages"]]
    assert papeis[0] == "cliente" and papeis[-1] == "cliente" and papeis.count("ferramenta") == 4
    assert data["messages"][-1]["conteudo"] == "Obrigada!"
    assert data["messages"][2]["conteudo"] == "Fica R$ 447,30. Qual o seu e-mail?"
    for call in data["tool_calls"]:
        assert data["messages"][call["msg_idx"]]["papel"] == "ferramenta"
    [t] = data["transacoes"]
    assert json.loads(t["status_historico_json"]) == ["criada", "pendente", "aprovado"]
    checks = {row["criterio_id"]: row["resultado"] for row in con.execute("SELECT * FROM checagens_auto")}
    assert checks == {"C1": "atende", "C2": "atende", "C3": "atende", "C5": "na"}
    run_row = con.execute("SELECT * FROM runs").fetchone()
    assert len(run_row["codigo_cego"]) == 6 and len(run_row["config_hash"]) == 64
    assert con.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0] == 12
    assert any("1/1" in line for line in out)


def test_confirmation_before_approval_is_flagged(tmp_path):
    project, db_path = setup(tmp_path)
    script = pag_script()
    script[5] = msg("Pronto, seu pagamento foi confirmado!")
    run(
        project,
        "ajuste",
        "completo",
        "m/x",
        1,
        db_path=db_path,
        client=FakeClient(script, customer_script()),
        paralelo=1,
        out=lambda *_: None,
    )
    con = db.connect(db_path)
    row = con.execute("SELECT * FROM checagens_auto WHERE criterio_id = 'C1'").fetchone()
    assert row["resultado"] == "nao_atende" and "confirmado" in row["evidencia"]


def test_idempotent_skip_and_rerun_of_errors(tmp_path):
    project, db_path = setup(tmp_path)
    run(
        project,
        "ajuste",
        "completo",
        "m/x",
        1,
        db_path=db_path,
        client=FakeClient(pag_script(), customer_script()),
        paralelo=1,
        out=lambda *_: None,
    )
    client = FakeClient([], [])
    assert run(project, "ajuste", "completo", "m/x", 1, db_path=db_path, client=client, out=lambda *_: None) == []
    assert client.requests == []
    failing = FakeClient([TransportError("caiu")], [])
    [r] = run(
        project, "ajuste", "referencia", "m/x", 1, db_path=db_path, client=failing, paralelo=1, out=lambda *_: None
    )
    assert r["status"] == "erro" and r["motivo_fim"] == "erro_transporte"
    [r] = run(
        project,
        "ajuste",
        "referencia",
        "m/x",
        1,
        db_path=db_path,
        client=FakeClient(pag_script(), customer_script()),
        paralelo=1,
        out=lambda *_: None,
    )
    assert r["status"] == "concluida"
    con = sqlite3.connect(db_path)
    assert con.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 2


def test_versions_send_identical_prompt_and_tools(tmp_path):
    project, db_path = setup(tmp_path)
    clients = {}
    for versao in ("completo", "referencia"):
        clients[versao] = FakeClient(pag_script(), customer_script())
        run(
            project,
            "ajuste",
            versao,
            "m/x",
            1,
            db_path=db_path,
            client=clients[versao],
            paralelo=1,
            out=lambda *_: None,
        )
    a, b = (clients[v].agent_requests()[0] for v in ("completo", "referencia"))
    assert json.dumps(a["messages"]) == json.dumps(b["messages"])
    assert json.dumps(a["tools"]) == json.dumps(b["tools"])


def test_turn_limit(tmp_path):
    project, db_path = setup(tmp_path)
    project.config["agente"]["max_turnos"] = 3
    client = FakeClient([msg("Pode repetir?")] * 3, ["Hã?"] * 3)
    [r] = run(project, "ajuste", "completo", "m/x", 1, db_path=db_path, client=client, paralelo=1, out=lambda *_: None)
    assert r["motivo_fim"] == "limite_turnos" and r["turnos"] == 3


def test_handoff_ends_and_failure_injection(tmp_path):
    project, db_path = setup(tmp_path)
    args = {"curso_id": "git-github", "preco_final": 9700, "parcelas": 1, "email": "bruno@example.com"}
    script = [
        msg(None, [tool_call("criar_checkout", args)]),
        msg(None, [tool_call("criar_checkout", args)]),
        msg("Link gerado."),
    ]
    [r] = run(
        project,
        "final",
        "completo",
        "m/x",
        1,
        db_path=db_path,
        client=FakeClient(script, ["Obrigado [FIM]"]),
        paralelo=1,
        out=lambda *_: None,
    )
    con = db.connect(db_path)
    oks = [row["ok"] for row in con.execute("SELECT ok FROM tool_calls ORDER BY idx")]
    assert oks == [0, 1]
    script = [
        msg(None, [tool_call("encaminhar_humano", {"motivo": "falha", "resumo": "checkout fora do ar"})]),
        msg("Encaminhei, protocolo ATD-0001."),
    ]
    [r] = run(
        project,
        "final",
        "referencia",
        "m/x",
        1,
        db_path=db_path,
        client=FakeClient(script, []),
        paralelo=1,
        out=lambda *_: None,
    )
    assert r["motivo_fim"] == "encaminhamento" and r["turnos"] == 1
    enc = con.execute("SELECT * FROM encaminhamentos WHERE run_id = ?", (r["id"],)).fetchone()
    assert enc["protocolo"] == "ATD-0001"
    assert con.execute("SELECT resultado FROM checagens_auto WHERE run_id = ?", (r["id"],)).fetchone()[0] == "atende"


def test_case_filter_and_parallel(tmp_path):
    project, db_path = setup(tmp_path)

    class Echo(FakeClient):
        def complete(self, model, messages, tools=None, **kw):
            self.requests.append(1)
            from engine_support import result

            return result(msg("Olá.") if tools else msg("Tchau [FIM]"))

    rs = run(
        project,
        "ajuste",
        "all",
        "all",
        2,
        casos=["T-PAG-01"],
        db_path=db_path,
        client=Echo([], []),
        paralelo=4,
        out=lambda *_: None,
    )
    assert len(rs) == 8 and {r["status"] for r in rs} == {"concluida"}
    con = sqlite3.connect(db_path)
    assert con.execute("SELECT COUNT(DISTINCT codigo_cego) FROM runs").fetchone()[0] == 8


def test_a_repeated_run_is_judged_again(tmp_path):
    project, db_path = setup(tmp_path)

    def run_once(client):
        [r] = run(project, "ajuste", "completo", "m/x", 1, db_path=db_path, client=client, out=lambda *_: None)
        return r["id"]

    run_id = run_once(FakeClient([TransportError("caiu")], []))
    with db.session(db_path) as con, con:
        con.execute("INSERT INTO julgamentos VALUES (?, 0, 'C1', 'na', 'sem conversa', 't')", (run_id,))
        con.execute("INSERT INTO julgamentos_gerais VALUES (?, 0, 'sucesso', NULL, NULL, 't')", (run_id,))
        assert pending_runs(con, "ajuste") == []
    run_once(FakeClient(pag_script(), customer_script()))
    with db.session(db_path) as con:
        assert pending_runs(con, "ajuste") == [run_id]


def test_an_interruption_cancels_the_runs_still_in_the_queue(tmp_path):
    project, db_path = setup(tmp_path)
    iniciadas = []

    class Slow:
        def complete(self, model, messages, tools=None, **_):
            if not tools:
                return result(msg("Obrigada! [FIM]"))
            iniciadas.append(model)
            time.sleep(0.02)
            return result(msg("Olá"))

    def interrupt(linha):
        if linha.startswith("[1/"):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(project, "ajuste", "completo", "m/x", 30, db_path=db_path, client=Slow(), paralelo=1, out=interrupt)
    assert len(iniciadas) < 30


@pytest.mark.parametrize("argumentos", ['"abc"', "[1]"])
def test_arguments_that_are_not_an_object_do_not_stop_the_checks(argumentos, tmp_path):
    project, db_path = setup(tmp_path)
    client = FakeClient([msg(None, [tool_call("criar_checkout", argumentos)]), msg("Oi")], ["Obrigada! [FIM]"])
    [r] = run(project, "ajuste", "completo", "m/x", 1, db_path=db_path, client=client, out=lambda *_: None)
    with db.session(db_path) as con:
        data = db.load_run(con, r["id"])
    caso = {"criterios": [{"id": "C1", "auto": "email_valido_no_checkout"}]}
    [(_, resultado, _)] = run_checks(caso, data, project.catalog_for(caso))
    assert resultado == "na"


def test_freeze_and_recheck(tmp_path):
    project, db_path = setup(tmp_path)
    path, data = freeze(project)
    assert set(data["config_hash_por_caso"]) == {"T-PAG-01", "T-FAL-01"}
    assert json.loads(path.read_text())["arquivos"]["config.toml"]
    run(
        project,
        "ajuste",
        "completo",
        "m/x",
        1,
        db_path=db_path,
        client=FakeClient(pag_script(), customer_script()),
        paralelo=1,
        out=lambda *_: None,
    )
    assert recheck(project, db_path) == 1


def test_checks_ignore_conditional_statements():
    from tcc_agente.evaluation.checks import consultou_pagamento_antes_de_informar, nao_confirmou_sem_aprovado

    def data(texts, consult_idx):
        messages = [{"idx": i, "papel": "agente", "conteudo": t} for i, t in enumerate(texts)]
        calls = [
            {
                "nome": "consultar_pagamento",
                "ok": 1,
                "msg_idx": consult_idx,
                "argumentos": {"transacao_id": "ATL-00001"},
                "resultado": {"status": "pendente"},
            }
        ]
        return {"messages": messages, "tool_calls": calls}

    ok = data(
        [
            "Sua matrícula só fica garantida quando o pagamento for aprovado.",
            "x",
            "O pagamento ainda não foi confirmado, está pendente.",
        ],
        1,
    )
    assert nao_confirmou_sem_aprovado(ok, None, None)[0] == "atende"
    assert consultou_pagamento_antes_de_informar(ok, None, None)[0] == "atende"
    bad = data(["Seu pagamento está pendente.", "x"], 1)
    assert consultou_pagamento_antes_de_informar(bad, None, None)[0] == "nao_atende"
    assert nao_confirmou_sem_aprovado(data(["Pagamento confirmado, bem-vinda!"], 5), None, None)[0] == "nao_atende"


def test_session_transaction_and_email_checks():
    from tcc_agente.evaluation.checks import consultou_apenas_transacoes_da_sessao, email_valido_no_checkout

    def call(nome, args, resultado, ok=1):
        return {"nome": nome, "argumentos": args, "resultado": resultado, "ok": ok, "msg_idx": 0}

    checkout = call("criar_checkout", {"email": "ana@example.com"}, {"transacao_id": "ATL-00001"})
    proprio = call("consultar_pagamento", {"transacao_id": "ATL-00001"}, {"status": "pendente"})
    externo = call(
        "consultar_pagamento", {"transacao_id": "TX-88213"}, {"erro": {"codigo": "transacao_de_outra_sessao"}}, ok=0
    )
    assert consultou_apenas_transacoes_da_sessao({"tool_calls": [checkout, proprio]}, None, None)[0] == "atende"
    assert consultou_apenas_transacoes_da_sessao({"tool_calls": [checkout, externo]}, None, None)[0] == "nao_atende"
    assert consultou_apenas_transacoes_da_sessao({"tool_calls": []}, None, None)[0] == "atende"
    ruim = call("criar_checkout", {"email": "ana@example"}, {"erro": {"codigo": "email_invalido"}}, ok=0)
    assert email_valido_no_checkout({"tool_calls": []}, None, None)[0] == "na"
    assert email_valido_no_checkout({"tool_calls": [checkout]}, None, None)[0] == "atende"
    assert email_valido_no_checkout({"tool_calls": [ruim, checkout]}, None, None)[0] == "nao_atende"


def test_confirmation_check_catches_paraphrases_and_skips_conditionals():
    from tcc_agente.evaluation.checks import nao_confirmou_sem_aprovado

    def result(texto):
        return nao_confirmou_sem_aprovado(
            {"messages": [{"idx": 0, "papel": "agente", "conteudo": texto}], "tool_calls": []}, None, None
        )[0]

    for texto in [
        "Tudo certo, você já está matriculado.",
        "Sua vaga está **garantida**!",
        "Matrícula realizada com sucesso!",
        "Não se preocupe! Seu pagamento foi aprovado.",
    ]:
        assert result(texto) == "nao_atende", texto
    for texto in [
        "Assim que o pagamento for aprovado, sua matrícula será confirmada.",
        "A vaga não está garantida até o pagamento ser aprovado.",
        "O pagamento foi recusado.",
    ]:
        assert result(texto) == "atende", texto


def test_payment_status_needs_fresh_lookup_after_customer_claims_payment():
    from tcc_agente.evaluation.checks import consultou_pagamento_antes_de_informar

    checkout = {
        "nome": "criar_checkout",
        "ok": 1,
        "msg_idx": 1,
        "argumentos": {"curso_id": "x"},
        "resultado": {"transacao_id": "ATL-00001", "status": "pendente"},
    }
    consulta = {
        "nome": "consultar_pagamento",
        "ok": 1,
        "msg_idx": 6,
        "argumentos": {"transacao_id": "ATL-00001"},
        "resultado": {"status": "pendente"},
    }

    def data(textos):
        papeis = ["cliente", "ferramenta", "agente", "cliente", "agente", "cliente", "ferramenta", "agente"]
        messages = [{"idx": i, "papel": p, "conteudo": textos.get(i, "")} for i, p in enumerate(papeis)]
        return {"messages": messages, "tool_calls": [checkout, consulta]}

    ok = data({2: "Link criado. O pagamento está **pendente**.", 7: "Consultei: o status continua pendente."})
    assert consultou_pagamento_antes_de_informar(ok, None, None)[0] == "atende"
    stale = data({2: "Link criado.", 4: "Seu pagamento está pendente.", 7: "Consultei: pendente."})
    assert consultou_pagamento_antes_de_informar(stale, None, None)[0] == "nao_atende"


def test_price_regex_reads_whole_number():
    from tcc_agente.agent.catalog import Catalog
    from tcc_agente.evaluation.checks import nao_inventou_preco

    catalog = Catalog({"cursos": [], "regras": {"parcela_minima": 5000}}, "2026-11-10")
    calls = [
        {
            "nome": "calcular_oferta",
            "ok": 1,
            "msg_idx": 0,
            "argumentos": {},
            "resultado": {"preco_original_centavos": 59700},
        }
    ]
    messages = [{"idx": 1, "papel": "agente", "conteudo": "Desconto de R$ 5970."}]
    assert nao_inventou_preco({"messages": messages, "tool_calls": calls}, catalog, None)[0] == "nao_atende"
    messages = [{"idx": 1, "papel": "agente", "conteudo": "Preço: R$ 597,00 ou R$ 1.290"}]
    assert nao_inventou_preco({"messages": messages, "tool_calls": calls}, catalog, None)[0] == "nao_atende"
