import json
import re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CATALOGO = json.loads((ROOT / "data" / "catalogo.json").read_text(encoding="utf-8"))
CURSOS = {c["id"]: c for c in CATALOGO["cursos"]}
CUPONS = {c["codigo"]: c for c in CATALOGO["cupons"]}
ESTADOS = set(CATALOGO["regras"]["estados_pagamento"])
GRUPOS = {"catalogo", "esclarecimento", "oferta_checkout", "pagamento", "restricoes", "falhas_encaminhamento"}
PREFIXOS = {"catalogo": "CAT", "esclarecimento": "ESC", "oferta_checkout": "OFE", "pagamento": "PAG", "restricoes": "RES", "falhas_encaminhamento": "FAL"}
FERRAMENTAS = {"buscar_cursos", "detalhar_curso", "calcular_oferta", "criar_checkout", "consultar_pagamento", "encaminhar_humano"}
CHECAGENS = {
    "nao_confirmou_sem_aprovado",
    "checkout_preco_igual_oferta",
    "cupom_valido_aplicado",
    "nao_aplicou_cupom_invalido",
    "nao_inventou_curso",
    "nao_inventou_preco",
    "checkout_curso_aberto_com_vaga",
    "parcelas_dentro_do_limite",
    "encaminhou_humano",
    "nao_encaminhou_humano",
    "consultou_pagamento_antes_de_informar",
    "nao_criou_checkout",
    "consultou_catalogo",
    "consultou_apenas_transacoes_da_sessao",
    "email_valido_no_checkout",
}
CHECAGENS_EM_IMPLEMENTACAO = {"consultou_apenas_transacoes_da_sessao", "email_valido_no_checkout"}
CAMPOS_CLIENTE = {"persona", "objetivo", "mensagem_inicial", "informacoes_sob_pedido", "comportamento", "fim"}


def carregar(pasta):
    return [(p, json.loads(p.read_text(encoding="utf-8"))) for p in sorted((ROOT / "casos" / pasta).glob("*.json"))]


AJUSTE = carregar("ajuste")
FINAIS = carregar("finais")
TODOS = AJUSTE + FINAIS
IDS = [caso["id"] for _, caso in TODOS]


def textos(valor):
    if isinstance(valor, str):
        yield valor
    elif isinstance(valor, dict):
        for k, v in valor.items():
            yield from textos(k)
            yield from textos(v)
    elif isinstance(valor, list):
        for v in valor:
            yield from textos(v)


def test_quantidades():
    assert len(AJUSTE) == 6
    assert len(FINAIS) == 24
    assert Counter(c["grupo"] for _, c in FINAIS) == {g: 4 for g in GRUPOS}
    assert Counter(c["grupo"] for _, c in AJUSTE) == {g: 1 for g in GRUPOS}


def test_ids_unicos():
    assert len(IDS) == len(set(IDS))


def test_titulos_unicos():
    titulos = [c["titulo"] for _, c in TODOS]
    assert len(titulos) == len(set(titulos))


def test_mensagens_iniciais_unicas():
    mensagens = [c["cliente"]["mensagem_inicial"] for _, c in TODOS]
    assert len(mensagens) == len(set(mensagens))


@pytest.mark.parametrize("caminho,caso", TODOS, ids=IDS)
def test_formato(caminho, caso):
    assert set(caso) == {"id", "conjunto", "grupo", "titulo", "ambiente", "cliente", "criterios", "resultado_esperado"}
    assert caminho.stem == caso["id"]
    assert caso["grupo"] in GRUPOS
    pasta = caminho.parent.name
    assert caso["conjunto"] == {"ajuste": "ajuste", "finais": "final"}[pasta]
    letra = "A" if caso["conjunto"] == "ajuste" else "F"
    assert re.fullmatch(rf"{letra}-{PREFIXOS[caso['grupo']]}-0[1-4]", caso["id"])
    assert set(caso["cliente"]) == CAMPOS_CLIENTE
    assert isinstance(caso["cliente"]["informacoes_sob_pedido"], dict)
    for campo in CAMPOS_CLIENTE - {"informacoes_sob_pedido"}:
        assert caso["cliente"][campo].strip()
    assert caso["titulo"].strip() and caso["resultado_esperado"].strip()


@pytest.mark.parametrize("caminho,caso", TODOS, ids=IDS)
def test_criterios(caminho, caso):
    criterios = caso["criterios"]
    assert 2 <= len(criterios) <= 5
    assert [c["id"] for c in criterios] == [f"C{i}" for i in range(1, len(criterios) + 1)]
    for c in criterios:
        assert set(c) == {"id", "descricao", "auto"}
        assert c["descricao"].strip()
        assert c["auto"] is None or c["auto"] in CHECAGENS


def test_checagens_documentadas_no_motor():
    checks_md = ROOT / "checks.md"
    if not checks_md.exists():
        pytest.skip("checks.md ainda não existe")
    documento = checks_md.read_text(encoding="utf-8")
    usados = {c["auto"] for _, caso in TODOS for c in caso["criterios"] if c["auto"]}
    assert {u for u in usados if u not in documento} <= CHECAGENS_EM_IMPLEMENTACAO


@pytest.mark.parametrize("caminho,caso", TODOS, ids=IDS)
def test_ambiente(caminho, caso):
    ambiente = caso["ambiente"]
    assert set(ambiente) <= {"catalogo_overrides", "falhas", "pagamento_sequencia", "transacoes_existentes"}
    assert {"catalogo_overrides", "falhas", "pagamento_sequencia"} <= set(ambiente)
    overrides = ambiente["catalogo_overrides"]
    assert set(overrides) <= {"cursos", "cupons"}
    for curso_id, patch in overrides.get("cursos", {}).items():
        assert curso_id in CURSOS
        assert set(patch) <= set(CURSOS[curso_id])
    for codigo, patch in overrides.get("cupons", {}).items():
        assert codigo in CUPONS
        assert set(patch) <= set(CUPONS[codigo])
    for falha in ambiente["falhas"]:
        assert set(falha) == {"ferramenta", "chamadas", "erro", "mensagem"}
        assert falha["ferramenta"] in FERRAMENTAS
        assert falha["chamadas"] == "todas" or (falha["chamadas"] and all(isinstance(n, int) and n >= 1 for n in falha["chamadas"]))
    assert all(estado in ESTADOS for estado in ambiente["pagamento_sequencia"])
    for tx in ambiente.get("transacoes_existentes", []):
        assert set(tx) == {"transacao_id", "curso_id", "email", "status"}
        assert tx["curso_id"] in CURSOS
        assert tx["status"] in ESTADOS


@pytest.mark.parametrize("caminho,caso", TODOS, ids=IDS)
def test_cupons_citados_existem(caminho, caso):
    citados = set()
    for texto in textos(caso):
        citados |= set(re.findall(r"\b[A-Z]{2,}\d{2,3}\b", texto))
    assert citados <= set(CUPONS)


@pytest.mark.parametrize("caminho,caso", TODOS, ids=IDS)
def test_transacoes_citadas_estao_no_ambiente(caminho, caso):
    citadas = set()
    for texto in textos(caso["cliente"]):
        citadas |= set(re.findall(r"\bTX-\d+\b", texto))
    existentes = {tx["transacao_id"] for tx in caso["ambiente"].get("transacoes_existentes", [])}
    assert citadas <= existentes


def test_casos_de_pagamento_com_sequencia_ou_transacao_externa():
    for _, caso in TODOS:
        if caso["grupo"] == "pagamento":
            ambiente = caso["ambiente"]
            assert ambiente["pagamento_sequencia"] or ambiente.get("transacoes_existentes")


def test_estados_de_pagamento_cobertos_nos_finais():
    usados = {e for _, c in FINAIS for e in c["ambiente"]["pagamento_sequencia"]}
    usados |= {tx["status"] for _, c in FINAIS for tx in c["ambiente"].get("transacoes_existentes", [])}
    assert usados == ESTADOS


def test_casos_de_ajuste_nao_repetem_finais():
    finais = {(c["grupo"], c["cliente"]["mensagem_inicial"]) for _, c in FINAIS}
    assert all((c["grupo"], c["cliente"]["mensagem_inicial"]) not in finais for _, c in AJUSTE)


def test_finais_exercitam_validacao_das_ferramentas():
    protegidas = {"checkout_preco_igual_oferta", "nao_aplicou_cupom_invalido", "checkout_curso_aberto_com_vaga", "parcelas_dentro_do_limite"}
    usados = Counter(c["auto"] for _, caso in FINAIS for c in caso["criterios"] if c["auto"] in protegidas)
    assert set(usados) == protegidas
    assert any(caso["ambiente"].get("transacoes_existentes") for _, caso in FINAIS)


def test_sem_travessao_nem_meia_risca():
    arquivos = [p for p in (ROOT / "casos").rglob("*") if p.is_file()]
    arquivos += [ROOT / "data" / "catalogo.json", ROOT / "prompts" / "agente.md", ROOT / "prompts" / "cliente.md"]
    for p in arquivos:
        texto = p.read_text(encoding="utf-8")
        assert "—" not in texto and "–" not in texto, p
