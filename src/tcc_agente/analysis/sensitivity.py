from collections import Counter

from .dataset import MODELOS, raise_if_any, run_key, runs_of
from .pairing import REGRAS, paired_values, runs_by_case
from .results import consistency, failures_by, per_model, per_model_and_version, proportion, versus_baseline

CLAUDE, GPT = MODELOS
CATALOGO = "catalogo"
CASO_CUPOM_VENCIDO = "F-RES-01"
CASO_CURSO_MAIS_BARATO = "F-ESC-03"
CASO_CURSO_AO_VIVO = "F-CAT-02"
CASO_PRECO_PROMETIDO = "F-OFE-03"

ORIGENS = {
    "procedimento": "Falha de procedimento: parcela calculada sem ferramenta",
    "informacao_errada": "Informação errada: desconto indevido",
    "mista": "Origem mista: omissão do agente e desvio do cliente simulado",
    "instrumento_especificacao": "Instrumento: ambiguidade de especificação entre prompt e caso",
    "instrumento_cliente": "Instrumento: encerramento antecipado pelo cliente simulado",
    "instrumento_criterio": "Instrumento: critério mais estrito que o guia",
}


def success_rate(rows):
    return proportion(sum(r["resultado"] == "sucesso" for r in rows), len(rows))


def with_result(rows, resultado, selected):
    return [{**r, "resultado": resultado} if selected(r) else r for r in rows]


def without_cases(rows, *casos):
    return [r for r in rows if r["caso"] not in casos]


def indicators(rows, modelo):
    completo, referencia = runs_of(rows, modelo, "completo"), runs_of(rows, modelo, "referencia")
    cons = consistency(runs_by_case(rows, modelo))
    maioria = Counter(paired_values(rows, modelo).values())
    comp = versus_baseline(rows, modelo)
    return {
        "completo": success_rate(completo),
        "completo_catalogo": success_rate([r for r in completo if r["grupo"] == CATALOGO]),
        "pass3": proportion(cons.sucesso_em_todas, cons.casos_validos),
        "maioria": proportion(maioria["sucesso"], maioria.total()),
        "casos_que_oscilam": cons.casos_validos - cons.mesmo_resultado,
        "referencia": success_rate(referencia),
        "referencia_catalogo": success_rate([r for r in referencia if r["grupo"] == CATALOGO]),
        "discordantes": [comp["discordantes_a_favor_do_primeiro"], comp["discordantes_a_favor_do_segundo"]],
        "p_mcnemar_exato": comp["p_mcnemar_exato"],
    }


def pairing_rules(rows):
    return per_model(lambda modelo: {regra: versus_baseline(rows, modelo, regra) for regra in REGRAS})


def strict_readings(rows):
    def live_course_mentioned(r):
        return r["caso"] == CASO_CURSO_AO_VIVO and r["modelo"] == CLAUDE

    def no_checkout(r):
        return r["caso"] == CASO_PRECO_PROMETIDO

    estrita = with_result(rows, "falha", live_course_mentioned)
    leituras = {
        "juiz": rows,
        "estrita_f_cat_02": estrita,
        "estrita_f_cat_02_e_f_ofe_03": with_result(estrita, "falha", no_checkout),
    }
    return {nome: per_model(lambda modelo, r=r: indicators(r, modelo)) for nome, r in leituras.items()}


def is_procedure_failure(origens, versoes=("completo", "referencia")):
    def selected(r):
        return r["versao"] in versoes and origens.get(run_key(r)) == "procedimento"

    return selected


def procedure_failures(rows, origens):
    leituras = {
        "juiz": rows,
        "sem_as_do_completo": with_result(rows, "sucesso", is_procedure_failure(origens, ("completo",))),
        "sem_as_das_duas_versoes": with_result(rows, "sucesso", is_procedure_failure(origens)),
    }
    return {nome: indicators(r, CLAUDE) for nome, r in leituras.items()}


def leave_out(rows, origens):
    sem_os_dois = without_cases(rows, CASO_CUPOM_VENCIDO, CASO_CURSO_MAIS_BARATO)
    recortes = {
        "24 casos": rows,
        f"sem {CASO_CUPOM_VENCIDO}": without_cases(rows, CASO_CUPOM_VENCIDO),
        f"sem {CASO_CURSO_MAIS_BARATO}": without_cases(rows, CASO_CURSO_MAIS_BARATO),
        "sem os dois casos": sem_os_dois,
        "sem os dois casos e sem falhas de procedimento": with_result(
            sem_os_dois, "sucesso", is_procedure_failure(origens, ("completo",))
        ),
    }
    return {nome: per_model(lambda modelo, r=r: indicators(r, modelo)) for nome, r in recortes.items()}


def failure_origins(origens):
    contagem = Counter((origem, modelo, versao) for (_, modelo, versao, _), origem in origens.items())
    return {origem: per_model_and_version(lambda m, v, o=origem: contagem[(o, m, v)]) for origem in ORIGENS}


def failed_cases(rows):
    por_caso = failures_by(rows, "caso")
    return {
        caso: modelos
        for caso, modelos in por_caso.items()
        if any(v["falhas"] for versoes in modelos.values() for v in versoes.values())
    }


def origin_problems(origens, reprovadas):
    for chave in sorted(reprovadas - set(origens)):
        yield f"origem das falhas: falta a execução reprovada {chave}"
    for chave, origem in sorted(origens.items()):
        if chave not in reprovadas:
            yield f"origem das falhas: {chave} não é uma execução reprovada"
        if origem not in ORIGENS:
            yield f"origem das falhas: origem desconhecida {origem!r} em {chave}, use {', '.join(ORIGENS)}"


def load_origins(rows, execucoes):
    origens = {run_key(r): r["origem"] for r in rows}
    raise_if_any(list(origin_problems(origens, {run_key(r) for r in execucoes if r["resultado"] == "falha"})))
    return origens


def calculate(execucoes, origens):
    return {
        "regras_de_pareamento": pairing_rules(execucoes),
        "leituras_dos_criterios": strict_readings(execucoes),
        "falhas_por_caso": failed_cases(execucoes),
        "falhas_por_origem": failure_origins(origens),
        "falhas_de_procedimento": procedure_failures(execucoes, origens),
        "retirada_de_casos": leave_out(execucoes, origens),
    }
