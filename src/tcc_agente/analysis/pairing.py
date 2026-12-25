from collections import Counter, defaultdict

from .dataset import EXECUCOES_POR_VERSAO, RESULTADOS_VALIDOS, runs_of


def by_repetition(execucoes):
    return sorted(execucoes, key=lambda r: int(r["repeticao"]))


def majority(resultados):
    contagem = Counter(resultados)
    for r in RESULTADOS_VALIDOS:
        if contagem[r] > len(resultados) / 2:
            return r
    return "inconclusivo"


def unanimity(resultados):
    if any(r not in RESULTADOS_VALIDOS for r in resultados):
        return "inconclusivo"
    return "sucesso" if set(resultados) == {"sucesso"} else "falha"


def repetition(numero):
    return lambda resultados: resultados[numero - 1]


REGRAS = {
    "repeticao_1": repetition(1),
    "repeticao_2": repetition(2),
    "repeticao_3": repetition(3),
    "maioria": majority,
    "unanimidade": unanimity,
}


def runs_by_case(rows, modelo, versao="completo"):
    por_caso = defaultdict(list)
    for r in runs_of(rows, modelo, versao):
        por_caso[r["caso"]].append(r)
    return dict(por_caso)


def paired_values(rows, modelo, regra="maioria"):
    aplicar = REGRAS[regra]
    return {
        caso: aplicar([r["resultado"] for r in by_repetition(execs)])
        for caso, execs in runs_by_case(rows, modelo).items()
    }


def baseline_values(rows, modelo):
    return {r["caso"]: r["resultado"] for r in runs_of(rows, modelo, "referencia")}


def paired_table(primeiro, segundo):
    a = b = c = d = excluidos = 0
    for caso in sorted(set(primeiro) | set(segundo)):
        par = (primeiro.get(caso), segundo.get(caso))
        if not set(par) <= set(RESULTADOS_VALIDOS):
            excluidos += 1
        elif par == ("sucesso", "sucesso"):
            a += 1
        elif par == ("sucesso", "falha"):
            b += 1
        elif par == ("falha", "sucesso"):
            c += 1
        else:
            d += 1
    return a, b, c, d, excluidos


def is_complete_case(execucoes):
    return len(execucoes) == EXECUCOES_POR_VERSAO["completo"] and all(
        r["resultado"] in RESULTADOS_VALIDOS for r in execucoes
    )
