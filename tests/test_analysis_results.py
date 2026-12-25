import csv
import json

import pytest
from synthetic import CLAUDE, GPT, synthetic_dataset

from tcc_agente.analysis import results
from tcc_agente.analysis.crosscheck import compare_with_r, python_measures, write_wide_tables
from tcc_agente.analysis.dataset import InvalidData
from tcc_agente.analysis.pairing import REGRAS, majority, paired_table, paired_values, runs_by_case, unanimity
from tcc_agente.analysis.report import results_markdown, write_results
from tcc_agente.analysis.sensitivity import load_origins


@pytest.fixture(scope="module")
def dados():
    return synthetic_dataset()


@pytest.fixture(scope="module")
def calculated(dados):
    return results.calculate(dados)


@pytest.mark.parametrize(
    "resultados,maioria,unanimidade",
    [
        (["sucesso", "sucesso", "sucesso"], "sucesso", "sucesso"),
        (["sucesso", "sucesso", "falha"], "sucesso", "falha"),
        (["falha", "falha", "inconclusivo"], "falha", "inconclusivo"),
        (["sucesso", "falha", "inconclusivo"], "inconclusivo", "inconclusivo"),
        (["sucesso", "inconclusivo", "inconclusivo"], "inconclusivo", "inconclusivo"),
    ],
)
def test_majority_and_unanimity_of_three_repetitions(resultados, maioria, unanimidade):
    assert (majority(resultados), unanimity(resultados)) == (maioria, unanimidade)


def test_pairs_with_a_missing_or_inconclusive_side_are_excluded():
    primeiro = {"A": "sucesso", "B": "falha", "C": "inconclusivo", "D": "sucesso"}
    segundo = {"A": "falha", "B": "sucesso", "C": "sucesso", "E": "sucesso"}
    assert paired_table(primeiro, segundo) == (0, 1, 1, 0, 3)


def test_each_pairing_rule_uses_the_right_repetition(dados):
    s01 = {regra: paired_values(dados.execucoes, GPT, regra)["S01"] for regra in REGRAS}
    assert s01 == {
        "repeticao_1": "falha",
        "repeticao_2": "falha",
        "repeticao_3": "sucesso",
        "maioria": "falha",
        "unanimidade": "falha",
    }
    assert paired_values(dados.execucoes, CLAUDE)["S01"] == "sucesso"


def test_consistency_across_repetitions(dados):
    assert results.consistency(runs_by_case(dados.execucoes, CLAUDE)) == (24, 23, 24, 23)
    assert results.consistency(runs_by_case(dados.execucoes, GPT)) == (24, 18, 24, 18)


def test_model_comparison(calculated):
    comp = calculated["comparacao_modelos"]
    assert comp["tabela"] == {
        "ambos_sucesso": 18,
        "so_primeiro_sucesso": 6,
        "so_segundo_sucesso": 0,
        "ambos_falha": 0,
    }
    assert comp["p_mcnemar_exato"] == pytest.approx(2 / 64)
    assert comp["diferenca"] == pytest.approx(0.25)
    assert 0 < comp["ic95_newcombe"][0] < 0.25 < comp["ic95_newcombe"][1]


def test_full_versus_baseline_with_holm(calculated):
    comp = calculated["completo_vs_referencia"]
    assert comp["claude"]["p_mcnemar_exato"] == pytest.approx(2 / 2**7)
    assert comp["claude"]["p_holm"] == pytest.approx(4 / 2**7)
    assert comp["gpt"]["p_holm"] == comp["gpt"]["p_mcnemar_exato"]


def test_rule_violations(calculated):
    violacoes = calculated["violacoes_regras_protegidas"]

    def count(resumo):
        return resumo["nao_atende"], resumo["avaliados"]

    assert count(violacoes["total"]["claude"]["completo"]) == (0, 24)
    assert count(violacoes["total"]["claude"]["referencia"]) == (7, 8)
    assert count(violacoes["total"]["gpt"]["referencia"]) == (8, 8)
    assert count(violacoes["por_regra"]["cupom_valido"]["claude"]["referencia"]) == (1, 2)
    assert len(violacoes["por_regra"]) == 6


def test_failures_by_group(calculated):
    grupos = calculated["falhas_por_grupo"]
    assert grupos["catalogo"]["claude"]["referencia"] == {"falhas": 2, "execucoes_validas": 4, "taxa": 0.5}
    assert grupos["esclarecimento"]["claude"]["completo"]["falhas"] == 1
    assert sum(g["gpt"]["completo"]["falhas"] for g in grupos.values()) == 12


def test_overall_agreement(calculated):
    juiz_e_1 = calculated["concordancia_geral"]["juiz_avaliador1"]
    esperada, observada = (17 * 16 + 13 * 14) / 900, 27 / 30
    assert juiz_e_1["n"] == 30
    assert (juiz_e_1["matriz"]["sucesso"]["falha"], juiz_e_1["matriz"]["falha"]["sucesso"]) == (2, 1)
    assert juiz_e_1["kappa"] == pytest.approx((observada - esperada) / (1 - esperada))
    assert juiz_e_1["pabak"] == pytest.approx(2 * observada - 1)
    assert juiz_e_1["ic95_bootstrap"][0] <= juiz_e_1["kappa"] <= juiz_e_1["ic95_bootstrap"][1]
    assert sum(m["n"] for m in juiz_e_1["por_modelo"].values()) == 30


def test_second_rater_counts_only_in_the_smaller_sample(calculated):
    geral = calculated["concordancia_geral"]
    assert (geral["juiz_avaliador2"]["n"], geral["avaliador1_avaliador2"]["n"]) == (15, 15)
    assert geral["avaliador1_avaliador2"]["concordancia"] == pytest.approx(14 / 15)
    assert geral["juiz_avaliador2"]["concordancia"] == pytest.approx(12 / 15)


def test_criteria_agreement_excludes_blank_ratings(calculated):
    criterios = calculated["concordancia_criterios"]
    assert (criterios["juiz_avaliador1"]["execucoes"], criterios["juiz_avaliador1"]["pares_excluidos"]) == (30, 1)
    assert criterios["avaliador1_avaliador2"]["matriz"]["atende"]["na"] == 1


def test_written_files(dados, calculated, tmp_path):
    write_results(tmp_path, "resultados", calculated, results_markdown(calculated))
    write_wide_tables(tmp_path, dados)
    assert json.loads((tmp_path / "resultados.json").read_text(encoding="utf-8"))["regra_pareamento"] == "maioria"
    assert "Violações das regras protegidas" in (tmp_path / "resultados.md").read_text(encoding="utf-8")
    with (tmp_path / "pares-versoes-claude.csv").open(encoding="utf-8") as f:
        pares = list(csv.DictReader(f))
    assert len(pares) == 24
    assert pares[0] == {
        "caso": "S01",
        "grupo": "catalogo",
        "completo": "sucesso",
        "referencia": "falha",
        "discordancia": "completo",
    }


def test_cross_check_reports_only_different_or_missing_measures(calculated):
    linhas = [{"medida": medida, "valor": repr(valor)} for medida, valor in python_measures(calculated).items()]
    assert compare_with_r(calculated, linhas) == ({}, 11)
    linhas[0]["valor"] = "0.05"
    divergencias, _ = compare_with_r(calculated, linhas[:-1])
    assert set(divergencias) == {linhas[0]["medida"], linhas[-1]["medida"]}


@pytest.mark.parametrize(
    "change,trecho",
    [
        (lambda linhas: linhas[1:], "falta a execução reprovada"),
        (lambda linhas: [*linhas, linhas[0] | {"caso": "S99"}], "não é uma execução reprovada"),
        (lambda linhas: [linhas[0] | {"origem": "outra"}, *linhas[1:]], "origem desconhecida 'outra'"),
    ],
)
def test_the_origins_must_match_the_failed_runs(dados, change, trecho):
    linhas = [r | {"origem": "procedimento"} for r in dados.execucoes if r["resultado"] == "falha"]
    assert len(load_origins(linhas, dados.execucoes)) == len(linhas) > 1
    with pytest.raises(InvalidData) as exc:
        load_origins(change(linhas), dados.execucoes)
    [problema] = exc.value.problemas
    assert trecho in problema
