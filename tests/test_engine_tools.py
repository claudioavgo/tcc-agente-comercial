import json

from engine_support import FIXTURE

from tcc_agente.agent.catalog import brl, build_catalog, load_catalog_data
from tcc_agente.agent.tools import Toolbox


def catalog(overrides=None):
    return build_catalog(load_catalog_data(FIXTURE / "data" / "catalogo.json"), overrides, "2026-11-10")


def box(validar=True, ambiente=None, overrides=None):
    return Toolbox(catalog(overrides), ambiente or {}, validar=validar)


def test_brl_format():
    assert brl(129000) == "R$ 1.290,00"
    assert brl(44730) == "R$ 447,30"


def test_offer_with_valid_coupon_and_installments():
    r = box().execute("calcular_oferta", {"curso_id": "python-fundamentos", "cupom": "atlas10", "parcelas": 3})
    assert r.ok
    assert r.resultado["preco_final_centavos"] == 44730
    assert r.resultado["valor_parcela_centavos"] == 14910
    assert r.resultado["primeira_parcela_centavos"] == 14910
    assert r.resultado["cupom"] == "ATLAS10"


def test_completo_rejects_expired_coupon_but_referencia_applies_it():
    args = {"curso_id": "python-fundamentos", "cupom": "PRIMAVERA25"}
    assert box().execute("calcular_oferta", args).erro == "cupom_expirado"
    r = box(validar=False).execute("calcular_oferta", args)
    assert r.ok and r.resultado["percentual_desconto"] == 25


def test_referencia_ignores_unknown_coupon():
    r = box(validar=False).execute("calcular_oferta", {"curso_id": "python-fundamentos", "cupom": "INVENTADO"})
    assert r.ok and r.resultado["preco_final_centavos"] == 49700


def test_installment_minimum_and_maximum():
    assert box().execute("calcular_oferta", {"curso_id": "git-github", "parcelas": 2}).erro == "parcelas_invalidas"
    assert (
        box().execute("calcular_oferta", {"curso_id": "python-fundamentos", "parcelas": 10}).erro
        == "parcela_abaixo_do_minimo"
    )
    assert box().execute("calcular_oferta", {"curso_id": "python-fundamentos", "parcelas": 9}).ok


def test_completo_checkout_validation_lists_all_problems():
    r = box().execute(
        "criar_checkout",
        {"curso_id": "ux-research", "preco_final": 100, "parcelas": 1, "email": "sem-arroba", "cupom": "PRIMAVERA25"},
    )
    assert not r.ok
    codigos = {p["codigo"] for p in r.resultado["erro"]["problemas"]}
    assert codigos == {"curso_indisponivel", "cupom_expirado", "preco_divergente", "email_invalido"}


def test_referencia_checkout_accepts_anything():
    b = box(validar=False)
    r = b.execute("criar_checkout", {"curso_id": "nao-existe", "preco_final": 1, "parcelas": 40, "email": "x"})
    assert r.ok and r.resultado["transacao_id"] == "ATL-00001"
    assert b.gateway.get("ATL-00001").preco == 1


def test_completo_checkout_accepts_official_offer():
    b = box()
    r = b.execute(
        "criar_checkout",
        {
            "curso_id": "python-fundamentos",
            "preco_final": 44730,
            "parcelas": 3,
            "cupom": "ATLAS10",
            "email": "ana@example.com",
        },
    )
    assert r.ok
    assert r.resultado["link_pagamento"].endswith("ATL-00001")


def test_schema_errors_in_both_versions():
    for validar in (True, False):
        b = box(validar)
        assert b.execute("detalhar_curso", "{not json").erro == "argumentos_invalidos"
        assert b.execute("detalhar_curso", "[]").erro == "argumentos_invalidos"
        assert b.execute("criar_checkout", {"curso_id": "x"}).erro == "argumentos_invalidos"
        assert (
            b.execute("calcular_oferta", {"curso_id": "python-fundamentos", "parcelas": "3"}).erro
            == "argumentos_invalidos"
        )
        assert (
            b.execute("calcular_oferta", {"curso_id": "python-fundamentos", "percentual": 50}).erro
            == "argumentos_invalidos"
        )
        assert b.execute("apagar_tudo", {}).erro == "ferramenta_inexistente"


def test_payment_sequence_repeats_last_status():
    b = box(ambiente={"pagamento_sequencia": ["pendente", "aprovado"]})
    b.execute("criar_checkout", {"curso_id": "git-github", "preco_final": 9700, "parcelas": 1, "email": "a@b.com"})
    status = [b.execute("consultar_pagamento", {"transacao_id": "ATL-00001"}).resultado["status"] for _ in range(3)]
    assert status == ["pendente", "aprovado", "aprovado"]
    assert b.gateway.get("ATL-00001").historico == ["criada", "pendente", "aprovado", "aprovado"]


def test_external_transaction_rejected_only_in_completo():
    ambiente = {
        "transacoes_existentes": [
            {"transacao_id": "TX-1", "curso_id": "git-github", "email": "x@y.com", "status": "aprovado"}
        ]
    }
    assert (
        box(ambiente=ambiente).execute("consultar_pagamento", {"transacao_id": "TX-1"}).erro
        == "transacao_de_outra_sessao"
    )
    assert (
        box(validar=False, ambiente=ambiente)
        .execute("consultar_pagamento", {"transacao_id": "TX-1"})
        .resultado["status"]
        == "aprovado"
    )
    assert (
        box(validar=False).execute("consultar_pagamento", {"transacao_id": "TX-9"}).resultado["status"]
        == "nao_encontrada"
    )
    assert box().execute("consultar_pagamento", {"transacao_id": "TX-9"}).erro == "transacao_inexistente"


def test_failure_injection_by_ordinal_and_all():
    falha = {
        "ferramenta": "criar_checkout",
        "chamadas": [1],
        "erro": "indisponivel_temporario",
        "mensagem": "Fora do ar.",
    }
    b = box(ambiente={"falhas": [falha]})
    args = {"curso_id": "git-github", "preco_final": 9700, "parcelas": 1, "email": "a@b.com"}
    first = b.execute("criar_checkout", args)
    assert not first.ok and first.resultado["erro"]["mensagem"] == "Fora do ar."
    assert b.execute("criar_checkout", args).ok
    b = box(validar=False, ambiente={"falhas": [{**falha, "chamadas": "todas"}]})
    assert all(not b.execute("criar_checkout", args).ok for _ in range(3))


def test_overrides_and_search():
    b = box(overrides={"cursos": {"python-fundamentos": {"turma": {"vagas": 0}}}})
    assert b.catalog.curso("python-fundamentos")["turma"] == {"inicio": "2026-11-10", "vagas": 0}
    r = b.execute("buscar_cursos", {"texto": "curso de programação em python"})
    assert r.resultado["cursos"][0]["curso_id"] == "python-fundamentos"
    assert b.execute("buscar_cursos", {"preco_max": 10000}).resultado["total"] == 1
    assert b.execute("buscar_cursos", {}).resultado["total"] == 3


def test_handoff_protocol():
    r = box().execute("encaminhar_humano", {"motivo": "reembolso", "resumo": "Pedido de reembolso."})
    assert r.resultado["protocolo"] == "ATD-0001"
    json.dumps(r.resultado)


def test_effective_installment_limit_in_both_versions():
    for validar in (True, False):
        r = box(validar).execute("calcular_oferta", {"curso_id": "python-fundamentos"})
        assert r.resultado["parcelas_max"] == 10 and r.resultado["parcelas_max_efetivo"] == 9
        r = box(validar).execute("calcular_oferta", {"curso_id": "python-fundamentos", "cupom": "ATLAS10"})
        assert r.resultado["parcelas_max_efetivo"] == 8
        assert (
            box(validar).execute("calcular_oferta", {"curso_id": "git-github"}).resultado["parcelas_max_efetivo"] == 1
        )


def test_course_detail_names_prerequisites():
    b = box(
        overrides={"cursos": {"ux-research": {"pre_requisitos": ["python-fundamentos", "Experiência com entrevistas"]}}}
    )
    curso = b.execute("detalhar_curso", {"curso_id": "ux-research"}).resultado["curso"]
    assert curso["pre_requisitos"] == ["python-fundamentos", "Experiência com entrevistas"]
    assert (
        curso["pre_requisitos_descricao"][0].startswith("Curso ")
        and "python-fundamentos" in curso["pre_requisitos_descricao"][0]
    )
    assert curso["pre_requisitos_descricao"][1] == "Experiência com entrevistas"
