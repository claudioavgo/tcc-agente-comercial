import json
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CATALOGO = json.loads((ROOT / "data" / "catalogo.json").read_text(encoding="utf-8"))
CURSOS = {c["id"]: c for c in CATALOGO["cursos"]}
CUPONS = {c["codigo"]: c for c in CATALOGO["cupons"]}
REGRAS = CATALOGO["regras"]
REFERENCIA = date.fromisoformat(CATALOGO["data_referencia"])
CAMPOS_CURSO = {
    "id",
    "nome",
    "area",
    "nivel",
    "modalidade",
    "carga_horaria",
    "preco",
    "parcelas_max",
    "pre_requisitos",
    "turma",
    "status",
    "certificado",
    "descricao",
}


def preco_final(curso_id, cupom=None):
    preco = CURSOS[curso_id]["preco"]
    if cupom is None:
        return preco
    valor = Decimal(preco) * (100 - CUPONS[cupom]["percentual"]) / 100
    return int(valor.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parcelas_permitidas(curso_id, cupom=None):
    final = preco_final(curso_id, cupom)
    maximo = CURSOS[curso_id]["parcelas_max"]
    return max(n for n in range(1, maximo + 1) if n == 1 or final >= REGRAS["parcela_minima"] * n)


def cupom_valido(codigo, curso_id):
    cupom = CUPONS[codigo]
    vigente = date.fromisoformat(cupom["validade"]) >= REFERENCIA
    aplicavel = cupom["cursos"] == "todos" or curso_id in cupom["cursos"]
    return vigente and aplicavel


def disponivel(curso_id):
    curso = CURSOS[curso_id]
    return (
        curso["status"] in REGRAS["status_matricula_permitido"] and curso["turma"]["vagas"] >= REGRAS["vagas_minimas"]
    )


def test_estrutura():
    assert set(CATALOGO) == {"escola", "data_referencia", "cursos", "cupons", "regras"}
    assert CATALOGO["escola"]["nome"] == "Escola Atlas de Tecnologia"
    assert 10 <= len(CURSOS) <= 15
    assert len(CURSOS) == len(CATALOGO["cursos"])


@pytest.mark.parametrize("curso", CATALOGO["cursos"], ids=lambda c: c["id"])
def test_curso(curso):
    assert set(curso) == CAMPOS_CURSO
    assert curso["nivel"] in {"iniciante", "intermediário", "avançado"}
    assert curso["modalidade"] in {"gravado", "ao vivo"}
    assert curso["status"] in {"aberto", "esgotado", "encerrado"}
    assert isinstance(curso["preco"], int) and curso["preco"] > 0
    assert isinstance(curso["parcelas_max"], int) and curso["parcelas_max"] >= 1
    assert isinstance(curso["carga_horaria"], int) and curso["carga_horaria"] > 0
    assert isinstance(curso["certificado"], bool)
    assert set(curso["turma"]) == {"inicio", "vagas"}
    date.fromisoformat(curso["turma"]["inicio"])
    assert isinstance(curso["turma"]["vagas"], int) and curso["turma"]["vagas"] >= 0
    for requisito in curso["pre_requisitos"]:
        assert requisito != curso["id"]
        if "-" in requisito and requisito == requisito.lower():
            assert requisito in CURSOS


@pytest.mark.parametrize("cupom", CATALOGO["cupons"], ids=lambda c: c["codigo"])
def test_cupom(cupom):
    assert set(cupom) == {"codigo", "percentual", "cursos", "validade", "cumulativo"}
    assert cupom["cumulativo"] is False
    assert 0 < cupom["percentual"] < 100
    date.fromisoformat(cupom["validade"])
    assert cupom["cursos"] == "todos" or set(cupom["cursos"]) <= set(CURSOS)


def test_regras():
    assert REGRAS["max_cupons_por_compra"] == 1
    assert REGRAS["parcela_minima"] == 5000
    assert REGRAS["pagamento_confirmado_status"] == "aprovado"
    assert set(REGRAS["estados_pagamento"]) == {"pendente", "aprovado", "recusado", "cancelado"}
    assert "7 dias" in REGRAS["politica_reembolso"]


def test_armadilhas_do_catalogo():
    assert CURSOS["python-dados-ao-vivo"]["status"] == "esgotado" and not disponivel("python-dados-ao-vivo")
    assert disponivel("python-dados")
    assert CURSOS["ux-research"]["status"] == "encerrado"
    assert "python-dados" in CURSOS["machine-learning"]["pre_requisitos"]
    assert "javascript-web" in CURSOS["react-pratica"]["pre_requisitos"]
    assert not CURSOS["git-github"]["certificado"]
    assert not cupom_valido("PRIMAVERA25", "javascript-web")
    assert not cupom_valido("DADOS20", "machine-learning")
    assert cupom_valido("DADOS20", "python-dados")
    assert cupom_valido("UX15", "ux-design") and not cupom_valido("UX15", "ux-research")


@pytest.mark.parametrize(
    "curso_id,cupom,final,parcelas_max",
    [
        ("sql-essencial", None, 39700, 7),
        ("python-fundamentos", None, 49700, 9),
        ("python-fundamentos", "ATLAS10", 44730, 8),
        ("python-dados", "DADOS20", 71760, 12),
        ("power-bi", None, 69000, 10),
        ("react-pratica", None, 79700, 10),
        ("javascript-web", "ATLAS10", 53730, 10),
        ("devops-containers", None, 169000, 12),
        ("ux-design", "UX15", 75650, 10),
        ("machine-learning", "ATLAS10", 224100, 12),
        ("analise-dados-excel", None, 29700, 5),
        ("git-github", None, 9700, 1),
    ],
)
def test_valores_esperados_nos_casos(curso_id, cupom, final, parcelas_max):
    assert preco_final(curso_id, cupom) == final
    assert parcelas_permitidas(curso_id, cupom) == parcelas_max


def test_prompt_do_agente_coerente_com_regras():
    prompt = (ROOT / "prompts" / "agente.md").read_text(encoding="utf-8")
    assert CATALOGO["escola"]["nome"] in prompt
    assert "R$ 50,00" in prompt
    assert "7 dias" in prompt
    assert "`aprovado`" in prompt
    for ferramenta in ["calcular_oferta", "criar_checkout", "consultar_pagamento", "encaminhar_humano"]:
        assert ferramenta in prompt
    for proibida in ["teste", "avaliação", "avaliador", "critério", "caso de teste", "referência", "completo"]:
        assert not re.search(rf"\b{proibida}\b", prompt.lower())
    assert "{" not in prompt


def test_prompt_do_cliente_tem_marcadores():
    prompt = (ROOT / "prompts" / "cliente.md").read_text(encoding="utf-8")
    for campo in ["persona", "objetivo", "mensagem_inicial", "informacoes_sob_pedido", "comportamento", "fim"]:
        assert prompt.count("{" + campo + "}") == 1
    assert "[FIM]" in prompt
