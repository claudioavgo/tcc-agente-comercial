import pytest
from synthetic import CLAUDE, GPT, synthetic_dataset, write_dataset

from tcc_agente.analysis.dataset import (
    Dataset,
    InvalidData,
    validate_agreement,
    validate_criteria,
    validate_criteria_agreement,
    validate_runs,
)


@pytest.fixture
def dados():
    return synthetic_dataset()


def assert_problem(rows, trecho):
    with pytest.raises(InvalidData) as exc:
        validate_runs(rows)
    assert any(trecho in p for p in exc.value.problemas), exc.value.problemas


def test_valid_files_load_without_warnings(dados, tmp_path):
    write_dataset(tmp_path, dados)
    assert Dataset.load(tmp_path) == dados


@pytest.mark.parametrize(
    "campo,valor,trecho",
    [
        ("resultado", "Sucesso", "resultado desconhecido"),
        ("versao", "ref", "versao desconhecida"),
        ("modelo", "claude-sonnet-5.5", "modelo desconhecido"),
        ("repeticao", "2", "duplicado"),
        ("repeticao", "4", "fora de 1 a 3"),
        ("tipo_falha", "outro", "sucesso com tipo_falha"),
        ("tempo_s", "nan", "tempo_s inválido"),
        ("tokens", "mil", "tokens inválido"),
        ("custo_usd", "-0.01", "custo_usd inválido"),
        ("grupo", "outro", "grupos divergentes"),
    ],
)
def test_invalid_field_is_reported(dados, campo, valor, trecho):
    dados.execucoes[0][campo] = valor
    assert_problem(dados.execucoes, trecho)


def test_missing_repetition_is_reported(dados):
    del dados.execucoes[2]
    assert_problem(dados.execucoes, f"caso S01, {CLAUDE}: 2 execuções de completo, esperado 3")


def test_missing_baseline_of_one_model_is_reported(dados):
    alvo = ("S05", GPT, "referencia")
    rows = [r for r in dados.execucoes if (r["caso"], r["modelo"], r["versao"]) != alvo]
    assert_problem(rows, f"caso S05, {GPT}: 0 execuções de referencia")


def test_unbalanced_groups_are_reported(dados):
    rows = [r | {"grupo": "restricoes"} if r["grupo"] == "falhas" else r for r in dados.execucoes]
    assert_problem(rows, "5 grupos, esperado 6")


def test_missing_column_and_empty_file_are_reported(dados):
    assert_problem([{k: v for k, v in r.items() if k != "custo_usd"} for r in dados.execucoes], "colunas ausentes")
    assert_problem([], "sem linhas")


def test_result_that_contradicts_the_criteria_is_a_warning(dados):
    reprovado = next(r for r in dados.criterios if r["resultado"] == "nao_atende")
    reprovado["resultado"] = "atende"
    [aviso] = validate_criteria(dados.criterios, dados.execucoes)
    assert "incoerente com os critérios" in aviso


def test_judge_label_must_match_the_exported_result(dados):
    primeira = dados.concordancia_geral[0]
    primeira["juiz"] = "falha" if primeira["juiz"] == "sucesso" else "sucesso"
    with pytest.raises(InvalidData, match="difere do resultado"):
        validate_agreement(dados.concordancia_geral, dados.execucoes, dados.criterios)


def test_sample_smaller_than_planned_is_a_warning(dados):
    avisos = validate_agreement(dados.concordancia_geral[:-1], dados.execucoes, dados.criterios)
    assert any("avaliador 1 julgou 29" in a for a in avisos)


def test_criterion_outside_the_sample_is_rejected(dados):
    dados.concordancia_criterios[0]["run_id"] = "inexistente"
    with pytest.raises(InvalidData, match="fora da amostra"):
        validate_criteria_agreement(dados.concordancia_criterios, dados.concordancia_geral)
