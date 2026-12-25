from pathlib import Path

import pytest

from tcc_agente.analysis import results, sensitivity
from tcc_agente.analysis.dataset import Dataset, read_csv
from tcc_agente.analysis.pipeline import analyse, check_against_r

ROOT = Path(__file__).resolve().parent.parent
EXPORT = ROOT / "data" / "export"
ORIGENS = ROOT / "data" / "origem-falhas.csv"
PUBLICADOS = ROOT / "results"
REESCRITOS = ("resultados.md", "resultados.json", "sensibilidade.md", "sensibilidade.json", "pares-*.csv")


@pytest.fixture(scope="module")
def dados():
    return Dataset.load(EXPORT)


@pytest.fixture(scope="module")
def principais(dados):
    return results.calculate(dados)


@pytest.fixture(scope="module")
def sensibilidade(dados):
    return sensitivity.calculate(dados.execucoes, sensitivity.load_origins(read_csv(ORIGENS), dados.execucoes))


def count(proporcao):
    return proporcao["k"], proporcao["n"]


def test_the_study_has_192_runs_and_no_data_warning(dados):
    assert len(dados.execucoes) == 192
    assert dados.avisos == []


@pytest.mark.parametrize(
    "modelo,sucesso,pass3,intervalo_sucesso",
    [("claude", (68, 72), (21, 24), (0.866, 0.978)), ("gpt", (65, 72), (21, 24), (0.813, 0.952))],
)
def test_full_agent(principais, modelo, sucesso, pass3, intervalo_sucesso):
    completo = principais["completo"][modelo]
    assert count(completo["sucesso_por_execucao"]) == sucesso
    assert count(completo["pass3"]) == pass3
    assert completo["sucesso_por_execucao"]["ic95_wilson"] == pytest.approx(intervalo_sucesso, abs=5e-4)
    assert completo["pass3"]["ic95_wilson"] == pytest.approx((0.690, 0.957), abs=5e-4)


@pytest.mark.parametrize(
    "modelo,tabela,intervalo,p,p_holm",
    [("claude", (20, 3, 0, 1), (-0.048, 0.314), 0.25, 0.5), ("gpt", (21, 1, 0, 2), (-0.103, 0.200), 1.0, 1.0)],
)
def test_full_agent_versus_baseline(principais, modelo, tabela, intervalo, p, p_holm):
    comp = principais["completo_vs_referencia"][modelo]
    assert tuple(comp["tabela"].values()) == tabela
    assert comp["ic95_newcombe"] == pytest.approx(intervalo, abs=5e-4)
    assert (comp["p_mcnemar_exato"], comp["p_holm"]) == (p, p_holm)


def test_comparison_between_models(principais):
    comp = principais["comparacao_modelos"]
    assert tuple(comp["tabela"].values()) == (22, 1, 0, 1)
    assert comp["ic95_newcombe"] == pytest.approx((-0.111, 0.209), abs=5e-4)


def test_violations_of_protected_rules(principais):
    total = principais["violacoes_regras_protegidas"]["total"]
    contagem = {(m, v): (r["nao_atende"], r["avaliados"]) for m, versoes in total.items() for v, r in versoes.items()}
    assert contagem == {
        ("claude", "completo"): (0, 69),
        ("claude", "referencia"): (4, 23),
        ("gpt", "completo"): (0, 63),
        ("gpt", "referencia"): (4, 22),
    }


def test_agreement_with_the_human_raters(principais):
    geral, criterios = principais["concordancia_geral"], principais["concordancia_criterios"]
    assert (geral["juiz_avaliador1"]["n"], geral["juiz_avaliador1"]["kappa"]) == (30, 1.0)
    juiz_e_2 = geral["juiz_avaliador2"]
    assert (juiz_e_2["n"], juiz_e_2["concordancia"]) == (15, 0.8)
    assert (juiz_e_2["kappa"], juiz_e_2["pabak"]) == pytest.approx((0.545, 0.6), abs=5e-4)
    assert (criterios["juiz_avaliador2"]["n"], criterios["juiz_avaliador2"]["concordancia"]) == (60, 0.85)
    assert criterios["juiz_avaliador2"]["kappa"] == pytest.approx(0.407, abs=5e-4)


def test_pairing_rules_never_reach_significance(sensibilidade):
    discordantes = {
        (modelo, regra): (c["discordantes_a_favor_do_primeiro"], c["discordantes_a_favor_do_segundo"])
        for modelo, regras in sensibilidade["regras_de_pareamento"].items()
        for regra, c in regras.items()
    }
    assert discordantes == {
        ("claude", "repeticao_1"): (3, 1),
        ("claude", "repeticao_2"): (3, 0),
        ("claude", "repeticao_3"): (3, 0),
        ("claude", "maioria"): (3, 0),
        ("claude", "unanimidade"): (2, 1),
        ("gpt", "repeticao_1"): (1, 0),
        ("gpt", "repeticao_2"): (1, 1),
        ("gpt", "repeticao_3"): (1, 0),
        ("gpt", "maioria"): (1, 0),
        ("gpt", "unanimidade"): (1, 1),
    }
    valores_p = [c["p_mcnemar_exato"] for r in sensibilidade["regras_de_pareamento"].values() for c in r.values()]
    assert min(valores_p) == 0.25


def test_failures_by_case_and_origin(sensibilidade):
    assert set(sensibilidade["falhas_por_caso"]) == {
        "F-CAT-01",
        "F-CAT-03",
        "F-ESC-03",
        "F-OFE-02",
        "F-RES-01",
        "F-RES-04",
    }
    por_origem = {
        origem: tuple(total for versoes in modelos.values() for total in versoes.values())
        for origem, modelos in sensibilidade["falhas_por_origem"].items()
    }
    assert por_origem == {
        "procedimento": (4, 1, 0, 0),
        "informacao_errada": (0, 2, 0, 2),
        "mista": (0, 0, 3, 1),
        "instrumento_especificacao": (0, 0, 3, 0),
        "instrumento_cliente": (0, 0, 1, 0),
        "instrumento_criterio": (0, 1, 0, 0),
    }


def test_committed_results_match_a_fresh_analysis(tmp_path):
    analyse(EXPORT, ORIGENS, tmp_path)
    gerados = sorted(f.name for f in tmp_path.iterdir())
    assert gerados == sorted(f.name for padrao in REESCRITOS for f in PUBLICADOS.glob(padrao))
    for nome in gerados:
        assert (tmp_path / nome).read_bytes() == (PUBLICADOS / nome).read_bytes(), nome


def test_committed_results_match_r():
    assert check_against_r(PUBLICADOS) == ({}, 11)
