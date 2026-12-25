import math

from ..evaluation.export import CONCORDANCIA_GERAL_COLUMNS, write_csv
from .dataset import MODELOS, RESULTADOS_VALIDOS
from .pairing import baseline_values, is_complete_case, paired_values, runs_by_case

TOLERANCIA = 1e-9


def discordance(primeiro, segundo, rotulo1, rotulo2):
    if primeiro == segundo or not {primeiro, segundo} <= set(RESULTADOS_VALIDOS):
        return ""
    return rotulo1 if primeiro == "sucesso" else rotulo2


def valid_or_blank(resultado):
    return resultado if resultado in RESULTADOS_VALIDOS else ""


def pass3(execucoes):
    return int(all(r["resultado"] == "sucesso" for r in execucoes)) if is_complete_case(execucoes) else ""


def version_pairs(execucoes, modelo, grupos):
    completo, referencia = paired_values(execucoes, modelo), baseline_values(execucoes, modelo)
    return [
        [
            caso,
            grupo,
            valid_or_blank(completo[caso]),
            valid_or_blank(referencia[caso]),
            discordance(completo[caso], referencia[caso], "completo", "referencia"),
        ]
        for caso, grupo in grupos.items()
    ]


def model_pairs(execucoes, grupos):
    (m1, a1), (m2, a2) = MODELOS.items()
    v1, v2 = paired_values(execucoes, m1), paired_values(execucoes, m2)
    c1, c2 = runs_by_case(execucoes, m1), runs_by_case(execucoes, m2)
    return [
        [
            caso,
            grupo,
            valid_or_blank(v1[caso]),
            valid_or_blank(v2[caso]),
            discordance(v1[caso], v2[caso], a1, a2),
            pass3(c1[caso]),
            pass3(c2[caso]),
        ]
        for caso, grupo in grupos.items()
    ]


def write_wide_tables(folder, dados):
    grupos = dict(sorted({r["caso"]: r["grupo"] for r in dados.execucoes}.items()))
    a1, a2 = MODELOS.values()
    for modelo, apelido in MODELOS.items():
        write_csv(
            folder / f"pares-versoes-{apelido}.csv",
            ("caso", "grupo", "completo", "referencia", "discordancia"),
            version_pairs(dados.execucoes, modelo, grupos),
        )
    write_csv(
        folder / "pares-modelos.csv",
        ("caso", "grupo", a1, a2, "discordancia", f"{a1}_pass3", f"{a2}_pass3"),
        model_pairs(dados.execucoes, grupos),
    )
    write_csv(
        folder / "pares-concordancia.csv",
        CONCORDANCIA_GERAL_COLUMNS,
        [
            [r[c] for c in CONCORDANCIA_GERAL_COLUMNS]
            for r in sorted(dados.concordancia_geral, key=lambda r: r["run_id"])
        ],
    )


def python_measures(resultados):
    medidas = {"modelos_p_exato": resultados["comparacao_modelos"]["p_mcnemar_exato"]}
    for apelido, comp in resultados["completo_vs_referencia"].items():
        medidas[f"versoes_{apelido}_p_exato"] = comp["p_mcnemar_exato"]
        medidas[f"versoes_{apelido}_p_holm"] = comp["p_holm"]
    for nome, par in resultados["concordancia_geral"].items():
        medidas[f"concordancia_{nome}_kappa"] = par["kappa"]
        medidas[f"concordancia_{nome}_percentual"] = par["concordancia"]
    return medidas


def parse_r_number(texto):
    return math.nan if texto.strip().upper() in ("", "NA", "NAN") else float(texto)


def same_value(a, b):
    a = math.nan if a is None else a
    return (math.isnan(a) and math.isnan(b)) or abs(a - b) <= TOLERANCIA


def compare_with_r(resultados, linhas_r):
    medidas = python_measures(resultados)
    valores_r = {r["medida"]: parse_r_number(r["valor"]) for r in linhas_r}
    return {
        medida: (medidas.get(medida), valores_r.get(medida))
        for medida in sorted(set(medidas) | set(valores_r))
        if medida not in medidas or medida not in valores_r or not same_value(medidas[medida], valores_r[medida])
    }, len(medidas)
