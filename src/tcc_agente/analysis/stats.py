import math
import random
from collections import Counter, defaultdict
from statistics import median, quantiles
from typing import NamedTuple

Z95 = 1.959963984540054
BOOTSTRAP_REPS = 5000
BOOTSTRAP_SEED = 2026
NAN = float("nan")


class BootstrapInterval(NamedTuple):
    inferior: float
    superior: float
    reamostragens: int
    indefinidas: int


def ratio(k, n):
    return k / n if n else NAN


def wilson(successes, n):
    if n == 0:
        return (NAN, NAN)
    p = successes / n
    denom = 1 + Z95**2 / n
    centre = (p + Z95**2 / (2 * n)) / denom
    half = Z95 * math.sqrt(p * (1 - p) / n + Z95**2 / (4 * n**2)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def exact_mcnemar(b, c):
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2**n
    return min(1.0, 2 * tail)


def paired_phi(a, b, c, d):
    denom = (a + b) * (c + d) * (a + c) * (b + d)
    if denom == 0:
        return 0.0
    num = a * d - b * c
    if num > 0:
        num = max(num - (a + b + c + d) / 2, 0)
    return num / math.sqrt(denom)


def newcombe_paired_diff(a, b, c, d):
    n = a + b + c + d
    if n == 0:
        return (NAN, NAN, NAN)
    p1, p2 = (a + b) / n, (a + c) / n
    l1, u1 = wilson(a + b, n)
    l2, u2 = wilson(a + c, n)
    phi = paired_phi(a, b, c, d)
    diff = p1 - p2
    dl = math.sqrt(max((p1 - l1) ** 2 - 2 * phi * (p1 - l1) * (u2 - p2) + (u2 - p2) ** 2, 0))
    du = math.sqrt(max((p2 - l2) ** 2 - 2 * phi * (p2 - l2) * (u1 - p1) + (u1 - p1) ** 2, 0))
    return diff, diff - dl, diff + du


def cohen_kappa(pairs, categorias):
    n = len(pairs)
    if n == 0:
        return (NAN, NAN, NAN)
    fora_da_escala = {x for p in pairs for x in p} - set(categorias)
    if fora_da_escala:
        raise ValueError(f"Rótulos fora da escala {categorias}: {sorted(fora_da_escala)}")
    po = sum(x == y for x, y in pairs) / n
    m1 = Counter(x for x, _ in pairs)
    m2 = Counter(y for _, y in pairs)
    pe = sum(m1[k] * m2[k] for k in categorias) / n**2
    kappa = NAN if math.isclose(pe, 1.0) else (po - pe) / (1 - pe)
    k = len(categorias)
    pabak = (k * po - 1) / (k - 1) if k > 1 else NAN
    return po, kappa, pabak


def bootstrap_kappa(pairs, categorias, reps=BOOTSTRAP_REPS, seed=BOOTSTRAP_SEED, clusters=None):
    if not pairs:
        return BootstrapInterval(NAN, NAN, reps, reps)
    por_bloco = defaultdict(list)
    for chave, par in zip(range(len(pairs)) if clusters is None else clusters, pairs, strict=True):
        por_bloco[chave].append(par)
    blocos = [por_bloco[k] for k in sorted(por_bloco)]
    rng = random.Random(seed)
    values = []
    for _ in range(reps):
        sample = [par for _ in blocos for par in blocos[rng.randrange(len(blocos))]]
        kappa = cohen_kappa(sample, categorias)[1]
        if not math.isnan(kappa):
            values.append(kappa)
    indefinidas = reps - len(values)
    if not values:
        return BootstrapInterval(NAN, NAN, reps, indefinidas)
    values.sort()
    m = len(values)
    return BootstrapInterval(values[math.floor(0.025 * m)], values[math.ceil(0.975 * m) - 1], reps, indefinidas)


def holm(p_values):
    m = len(p_values)
    ajustados = {}
    acumulado = 0.0
    for posicao, (chave, p) in enumerate(sorted(p_values.items(), key=lambda item: item[1])):
        acumulado = max(acumulado, min(1.0, (m - posicao) * p))
        ajustados[chave] = acumulado
    return ajustados


def median_and_quartiles(values):
    if not values:
        return (NAN, NAN, NAN)
    if len(values) == 1:
        return (values[0], NAN, NAN)
    q1, _, q3 = quantiles(values, n=4, method="inclusive")
    return (median(values), q1, q3)
