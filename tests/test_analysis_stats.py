import math

import pytest

from tcc_agente.analysis.stats import (
    bootstrap_kappa,
    cohen_kappa,
    exact_mcnemar,
    holm,
    median_and_quartiles,
    newcombe_paired_diff,
    wilson,
)

BINARIA = ("sucesso", "falha")


def expand(tabela):
    return [par for par, vezes in tabela.items() for _ in range(vezes)]


@pytest.mark.parametrize(
    "successes,n,lower,upper",
    [(81, 263, 0.2553, 0.3662), (15, 148, 0.0624, 0.1605), (0, 20, 0.0, 0.1611), (1, 29, 0.0061, 0.1718)],
)
def test_wilson_matches_newcombe_on_single_proportions(successes, n, lower, upper):
    assert wilson(successes, n) == pytest.approx((lower, upper), abs=1e-4)


def test_wilson_without_observations_is_undefined():
    assert all(math.isnan(v) for v in wilson(0, 0))


@pytest.mark.parametrize("b,c,p", [(6, 0, 2 / 64), (0, 5, 2 / 32), (1, 7, 2 * 9 / 256), (4, 4, 1.0), (0, 0, 1.0)])
def test_exact_mcnemar_is_a_two_sided_binomial_test_on_discordant_pairs(b, c, p):
    assert exact_mcnemar(b, c) == pytest.approx(p)
    assert exact_mcnemar(b, c) == exact_mcnemar(c, b)


@pytest.mark.parametrize(
    "celulas,lower,upper",
    [
        ((36, 12, 2, 0), 0.0569, 0.3404),
        ((20, 12, 2, 16), 0.0562, 0.3292),
        ((18, 12, 2, 18), 0.0562, 0.3290),
        ((36, 14, 0, 0), 0.1528, 0.4167),
        ((35, 14, 0, 1), 0.1461, 0.4175),
        ((18, 14, 0, 18), 0.1441, 0.3963),
        ((2, 97, 1, 0), 0.8721, 0.9854),
        ((1, 97, 1, 1), 0.8736, 0.9850),
        ((0, 29, 1, 0), 0.6666, 0.9882),
        ((1, 98, 0, 1), 0.9171, 0.9916),
        ((0, 30, 0, 0), 0.8395, 1.0),
        ((54, 0, 0, 0), -0.0664, 0.0664),
        ((53, 0, 0, 1), -0.0729, 0.0729),
        ((30, 0, 0, 24), -0.0358, 0.0358),
        ((27, 0, 0, 27), -0.0351, 0.0351),
    ],
)
def test_newcombe_matches_method_10_on_paired_proportions(celulas, lower, upper):
    assert newcombe_paired_diff(*celulas)[1:] == pytest.approx((lower, upper), abs=1e-4)


def test_newcombe_without_pairs_is_undefined():
    assert all(math.isnan(v) for v in newcombe_paired_diff(0, 0, 0, 0))


def test_kappa_and_pabak_of_a_known_table():
    tabela = {
        ("sucesso", "sucesso"): 20,
        ("sucesso", "falha"): 5,
        ("falha", "sucesso"): 10,
        ("falha", "falha"): 15,
    }
    assert cohen_kappa(expand(tabela), BINARIA) == pytest.approx((0.7, 0.4, 0.4))


def test_kappa_drops_with_high_prevalence_while_pabak_does_not():
    tabela = {
        ("sucesso", "sucesso"): 85,
        ("sucesso", "falha"): 5,
        ("falha", "sucesso"): 5,
        ("falha", "falha"): 5,
    }
    assert cohen_kappa(expand(tabela), BINARIA) == pytest.approx((0.9, 0.08 / 0.18, 0.8))


def test_pabak_uses_the_number_of_categories_of_the_scale():
    pares = expand({("sucesso", "sucesso"): 8, ("falha", "sucesso"): 2})
    concordancia, _, pabak = cohen_kappa(pares, ("sucesso", "falha", "inconclusivo"))
    assert pabak == pytest.approx((3 * concordancia - 1) / 2)


def test_a_single_category_leaves_kappa_undefined():
    concordancia, kappa, pabak = cohen_kappa([("sucesso", "sucesso")] * 15, BINARIA)
    assert (concordancia, pabak) == (1.0, 1.0) and math.isnan(kappa)


def test_a_label_outside_the_scale_is_rejected():
    with pytest.raises(ValueError, match="fora da escala"):
        cohen_kappa([("sucesso", "talvez")], BINARIA)


def test_bootstrap_counts_undefined_resamples_and_is_reproducible():
    pares = [("sucesso", "sucesso")] * 13 + [("falha", "falha"), ("sucesso", "falha")]
    intervalo = bootstrap_kappa(pares, BINARIA, reps=2000)
    assert intervalo.reamostragens == 2000 and 0 < intervalo.indefinidas < 2000
    assert intervalo.inferior <= intervalo.superior
    assert intervalo == bootstrap_kappa(pares, BINARIA, reps=2000)


def test_bootstrap_resamples_whole_clusters():
    pares = [("sucesso", "sucesso"), ("falha", "falha")] * 5
    um_bloco = bootstrap_kappa(pares, BINARIA, reps=50, clusters=["A"] * 10)
    assert (um_bloco.inferior, um_bloco.superior, um_bloco.indefinidas) == (1.0, 1.0, 0)


def test_bootstrap_without_any_defined_resample():
    intervalo = bootstrap_kappa([("sucesso", "sucesso")] * 15, BINARIA, reps=100)
    assert intervalo.indefinidas == 100 and math.isnan(intervalo.inferior)


def test_holm_adjusts_in_order_and_caps_at_one():
    assert holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})
    assert holm({"a": 0.7, "b": 0.9}) == {"a": 1.0, "b": 1.0}


def test_quartiles_follow_type_7_of_r():
    assert median_and_quartiles([1.0, 2.0, 3.0, 4.0]) == (2.5, 1.75, 3.25)
    assert all(math.isnan(v) for v in median_and_quartiles([]))
    mediana, q1, q3 = median_and_quartiles([5.0])
    assert mediana == 5.0 and math.isnan(q1) and math.isnan(q3)
