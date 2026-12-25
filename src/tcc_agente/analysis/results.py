import math
from collections import Counter
from typing import NamedTuple

from ..evaluation.rubric import RESULTADOS_CRITERIO
from .dataset import (
    CAMPOS_NUMERICOS,
    CASOS_ESPERADOS,
    EXECUCOES_POR_VERSAO,
    MODELOS,
    RESULTADOS,
    RESULTADOS_VALIDOS,
    VERSOES,
    runs_of,
)
from .pairing import baseline_values, is_complete_case, paired_table, paired_values, runs_by_case
from .stats import (
    NAN,
    BootstrapInterval,
    bootstrap_kappa,
    cohen_kappa,
    exact_mcnemar,
    holm,
    median_and_quartiles,
    newcombe_paired_diff,
    ratio,
    wilson,
)

PARES_AVALIADORES = {
    "juiz_avaliador1": ("juiz", "avaliador1"),
    "juiz_avaliador2": ("juiz", "avaliador2"),
    "avaliador1_avaliador2": ("avaliador1", "avaliador2"),
}

KAPPA_INDEFINIDO = (
    "Os dois avaliadores usaram uma única e mesma categoria; a concordância esperada é 1 e o kappa não é definido. "
    "Use a concordância simples e o PABAK."
)
KAPPA_NULO = (
    "Um dos avaliadores usou uma única categoria. Nesse caso o kappa é 0 por construção, qualquer que seja a "
    "concordância; use a concordância simples e o PABAK."
)


class Consistency(NamedTuple):
    casos_validos: int
    sucesso_em_todas: int
    sucesso_em_alguma: int
    mesmo_resultado: int


def per_model(calculate):
    return {apelido: calculate(modelo) for modelo, apelido in MODELOS.items()}


def per_model_and_version(calculate):
    return per_model(lambda modelo: {versao: calculate(modelo, versao) for versao in VERSOES})


def groups_of(rows):
    return sorted({r["grupo"] for r in rows})


def proportion(k, n):
    return {"k": k, "n": n, "taxa": ratio(k, n), "ic95_wilson": list(wilson(k, n))}


def consistency(por_caso):
    validos = [{r["resultado"] for r in execs} for execs in por_caso.values() if is_complete_case(execs)]
    return Consistency(
        len(validos),
        sum(resultados == {"sucesso"} for resultados in validos),
        sum("sucesso" in resultados for resultados in validos),
        sum(len(resultados) == 1 for resultados in validos),
    )


def runs_performed(rows):
    def count(modelo, versao):
        c = Counter(r["resultado"] for r in runs_of(rows, modelo, versao))
        return {
            "previstas": EXECUCOES_POR_VERSAO[versao] * CASOS_ESPERADOS,
            "registradas": sum(c.values()),
            **{resultado: c[resultado] for resultado in RESULTADOS},
        }

    return per_model_and_version(count)


def group_summary(por_caso):
    cons = consistency(por_caso)
    execucoes = [r for execs in por_caso.values() if is_complete_case(execs) for r in execs]
    return {
        "casos_validos": cons.casos_validos,
        "pass3": cons.sucesso_em_todas,
        "execucoes_sucesso": sum(r["resultado"] == "sucesso" for r in execucoes),
        "execucoes": len(execucoes),
    }


def full_version(rows):
    def calculate(modelo):
        validas = [r for r in runs_of(rows, modelo, "completo") if r["resultado"] in RESULTADOS_VALIDOS]
        por_caso = runs_by_case(rows, modelo)
        cons = consistency(por_caso)
        return {
            "sucesso_por_execucao": proportion(sum(r["resultado"] == "sucesso" for r in validas), len(validas)),
            "casos": len(por_caso),
            "casos_validos": cons.casos_validos,
            "pass3": proportion(cons.sucesso_em_todas, cons.casos_validos),
            "sucesso_em_alguma": proportion(cons.sucesso_em_alguma, cons.casos_validos),
            "mesmo_resultado": proportion(cons.mesmo_resultado, cons.casos_validos),
            "por_grupo": {
                grupo: group_summary({k: v for k, v in por_caso.items() if v[0]["grupo"] == grupo})
                for grupo in groups_of(rows)
            },
        }

    return per_model(calculate)


def comparison(celulas, primeiro, segundo):
    a, b, c, d, excluidos = celulas
    n = a + b + c + d
    diff, inferior, superior = newcombe_paired_diff(a, b, c, d)
    return {
        "primeiro": primeiro,
        "segundo": segundo,
        "tabela": {"ambos_sucesso": a, "so_primeiro_sucesso": b, "so_segundo_sucesso": c, "ambos_falha": d},
        "pares_validos": n,
        "pares_excluidos": excluidos,
        "sucesso_primeiro": a + b,
        "sucesso_segundo": a + c,
        "diferenca": diff,
        "ic95_newcombe": [inferior, superior],
        "discordantes_a_favor_do_primeiro": b,
        "discordantes_a_favor_do_segundo": c,
        "p_mcnemar_exato": exact_mcnemar(b, c) if n else NAN,
    }


def versus_baseline(rows, modelo, regra="maioria"):
    celulas = paired_table(paired_values(rows, modelo, regra), baseline_values(rows, modelo))
    return comparison(celulas, "completo", "referencia")


def full_versus_baseline(rows):
    saida = per_model(lambda modelo: versus_baseline(rows, modelo))
    ajustados = holm({m: v["p_mcnemar_exato"] for m, v in saida.items() if v["pares_validos"]})
    for apelido, v in saida.items():
        v["p_holm"] = ajustados.get(apelido, NAN)
    return saida


def model_comparison(rows):
    primeiro, segundo = MODELOS
    celulas = paired_table(paired_values(rows, primeiro), paired_values(rows, segundo))
    return comparison(celulas, MODELOS[primeiro], MODELOS[segundo])


def failures_by_type(rows):
    def count(tipo):
        return per_model_and_version(lambda m, v: sum(r["tipo_falha"] == tipo for r in runs_of(rows, m, v)))

    return {tipo: count(tipo) for tipo in sorted({r["tipo_falha"] for r in rows if r["tipo_falha"]})}


def failures_by(rows, campo):
    def calculate(valor):
        def count(modelo, versao):
            validas = [
                r for r in runs_of(rows, modelo, versao) if r[campo] == valor and r["resultado"] in RESULTADOS_VALIDOS
            ]
            falhas = sum(r["resultado"] == "falha" for r in validas)
            return {"falhas": falhas, "execucoes_validas": len(validas), "taxa": ratio(falhas, len(validas))}

        return per_model_and_version(count)

    return {valor: calculate(valor) for valor in sorted({r[campo] for r in rows})}


def numeric_summary(values):
    mediana, q1, q3 = median_and_quartiles(values)
    return {"n": len(values), "mediana": mediana, "q1": q1, "q3": q3, "soma": sum(values)}


def time_and_cost(rows):
    def calculate(modelo, versao):
        execucoes = runs_of(rows, modelo, versao)
        return {c: numeric_summary([float(r[c]) for r in execucoes if r[c].strip()]) for c in CAMPOS_NUMERICOS}

    return per_model_and_version(calculate)


def violations(criterios):
    protegidos = [r for r in criterios if r["regra_protegida"].strip()]

    def summarize(linhas):
        c = Counter(r["resultado"] for r in linhas)
        violacoes = [r for r in linhas if r["resultado"] == "nao_atende"]
        avaliados = c["atende"] + c["nao_atende"]
        return {
            "nao_atende": c["nao_atende"],
            "atende": c["atende"],
            "na": c["na"],
            "avaliados": avaliados,
            "taxa": ratio(c["nao_atende"], avaliados),
            "execucoes_com_violacao": len({r["run_id"] for r in violacoes}),
            "casos_com_violacao": len({r["caso"] for r in violacoes}),
        }

    def by_rule(regra):
        linhas = [r for r in protegidos if r["regra_protegida"].strip() == regra]
        return per_model_and_version(lambda m, v: summarize(runs_of(linhas, m, v)))

    return {
        "por_regra": {regra: by_rule(regra) for regra in sorted({r["regra_protegida"].strip() for r in protegidos})},
        "total": per_model_and_version(lambda m, v: summarize(runs_of(protegidos, m, v))),
    }


def pair_agreement(linhas, colunas, categorias, clusters=None):
    c1, c2 = colunas
    pares = [(r[c1], r[c2]) for r in linhas]
    po, kappa, pabak = cohen_kappa(pares, categorias)
    matriz = Counter(pares)
    avisos = []
    ic = BootstrapInterval(NAN, NAN, 0, 0)
    if pares and math.isnan(kappa):
        avisos.append(KAPPA_INDEFINIDO)
    elif pares:
        ic = bootstrap_kappa(pares, categorias, clusters=clusters)
        if len({x for x, _ in pares}) == 1 or len({y for _, y in pares}) == 1:
            avisos.append(KAPPA_NULO)
        if ic.indefinidas:
            avisos.append(
                f"Em {ic.indefinidas} de {ic.reamostragens} reamostragens todas as avaliações caíram numa só categoria "
                "e o kappa não foi definido; essas reamostragens foram descartadas. "
                f"Com {len(pares)} pares, o intervalo é instável e deve ser lido apenas como indicação."
            )

    def by_model(modelo):
        do_modelo = [r[c1] == r[c2] for r in linhas if r["modelo"] == modelo]
        iguais = sum(do_modelo)
        return {"n": len(do_modelo), "iguais": iguais, "concordancia": ratio(iguais, len(do_modelo))}

    return {
        "n": len(pares),
        "categorias": list(categorias),
        "matriz": {l1: {l2: matriz[(l1, l2)] for l2 in categorias} for l1 in categorias},
        "concordancia": po,
        "kappa": kappa,
        "ic95_bootstrap": [ic.inferior, ic.superior],
        "reamostragens": ic.reamostragens,
        "reamostragens_indefinidas": ic.indefinidas,
        "pabak": pabak,
        "avisos": avisos,
        "por_modelo": per_model(by_model),
    }


def rated_runs(concordancia_geral, avaliador):
    return {r["run_id"] for r in concordancia_geral if avaliador != "avaliador2" or r["avaliador2"]}


def rated_rows(rows, amostra, colunas):
    da_amostra = [r for r in rows if r["run_id"] in amostra]
    julgadas = [r for r in da_amostra if all(r[c] for c in colunas)]
    return julgadas, len(da_amostra) - len(julgadas)


def overall_agreement(concordancia_geral):
    rotulos = {r[c] for r in concordancia_geral for par in PARES_AVALIADORES.values() for c in par}
    categorias = RESULTADOS if "inconclusivo" in rotulos else RESULTADOS_VALIDOS
    saida = {}
    for nome, colunas in PARES_AVALIADORES.items():
        amostra = rated_runs(concordancia_geral, colunas[1])
        linhas, excluidos = rated_rows(concordancia_geral, amostra, colunas)
        saida[nome] = {**pair_agreement(linhas, colunas, categorias), "pares_excluidos": excluidos}
    return saida


def criteria_agreement(concordancia_criterios, concordancia_geral):
    saida = {}
    for nome, colunas in PARES_AVALIADORES.items():
        amostra = rated_runs(concordancia_geral, colunas[1])
        linhas, excluidos = rated_rows(concordancia_criterios, amostra, colunas)
        execucoes = [r["run_id"] for r in linhas]
        saida[nome] = {
            **pair_agreement(linhas, colunas, RESULTADOS_CRITERIO, clusters=execucoes),
            "execucoes": len(set(execucoes)),
            "pares_excluidos": excluidos,
        }
    return saida


def calculate(dados):
    return {
        "regra_pareamento": "maioria",
        "modelos": {apelido: modelo for modelo, apelido in MODELOS.items()},
        "execucoes_realizadas": runs_performed(dados.execucoes),
        "completo": full_version(dados.execucoes),
        "completo_vs_referencia": full_versus_baseline(dados.execucoes),
        "comparacao_modelos": model_comparison(dados.execucoes),
        "falhas_por_tipo": failures_by_type(dados.execucoes),
        "falhas_por_grupo": failures_by(dados.execucoes, "grupo"),
        "tempo_consumo_custo": time_and_cost(dados.execucoes),
        "violacoes_regras_protegidas": violations(dados.criterios),
        "concordancia_geral": overall_agreement(dados.concordancia_geral),
        "concordancia_criterios": criteria_agreement(dados.concordancia_criterios, dados.concordancia_geral),
        "avisos_dos_dados": dados.avisos,
    }
