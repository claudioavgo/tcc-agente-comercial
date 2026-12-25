import csv
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from ..evaluation.export import (
    CONCORDANCIA_CRITERIOS_COLUMNS,
    CONCORDANCIA_GERAL_COLUMNS,
    CRITERIOS_COLUMNS,
    EXECUCOES_COLUMNS,
)
from ..evaluation.rubric import RESULTADOS_CRITERIO

RESULTADOS = ("sucesso", "falha", "inconclusivo")
RESULTADOS_VALIDOS = ("sucesso", "falha")
MODELOS = {"anthropic/claude-sonnet-5.5": "claude", "openai/gpt-6.1-sol": "gpt"}
EXECUCOES_POR_VERSAO = {"completo": 3, "referencia": 1}
VERSOES = tuple(EXECUCOES_POR_VERSAO)
AVALIADORES = ("juiz", "avaliador1", "avaliador2")
CAMPOS_NUMERICOS = ("tempo_s", "tokens", "custo_usd")
CASOS_ESPERADOS = 24
GRUPOS_ESPERADOS = 6
CASOS_POR_GRUPO = 4
AMOSTRA_AVALIADOR1 = 30
AMOSTRA_AVALIADOR2 = 15

ARQUIVOS = {
    "execucoes": "execucoes.csv",
    "criterios": "criterios.csv",
    "concordancia_geral": "concordancia-geral.csv",
    "concordancia_criterios": "concordancia-criterios.csv",
}


class InvalidData(ValueError):
    def __init__(self, problemas):
        self.problemas = list(problemas)
        super().__init__("Dados inválidos:\n- " + "\n- ".join(self.problemas))


@dataclass
class Dataset:
    execucoes: list
    criterios: list
    concordancia_geral: list
    concordancia_criterios: list
    avisos: list = field(default_factory=list)

    @classmethod
    def load(cls, folder):
        dados = cls(**{nome: read_csv(Path(folder) / arquivo) for nome, arquivo in ARQUIVOS.items()})
        validate_runs(dados.execucoes)
        dados.avisos += validate_criteria(dados.criterios, dados.execucoes)
        dados.avisos += validate_agreement(dados.concordancia_geral, dados.execucoes, dados.criterios)
        validate_criteria_agreement(dados.concordancia_criterios, dados.concordancia_geral)
        return dados


def read_csv(path):
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run_key(row):
    return (row["caso"].strip(), row["modelo"], row["versao"], row["repeticao"].strip())


def runs_of(rows, modelo, versao):
    return [r for r in rows if r["modelo"] == modelo and r["versao"] == versao]


def is_blank_or_non_negative(texto):
    if texto.strip() == "":
        return True
    try:
        x = float(texto)
    except ValueError:
        return False
    return math.isfinite(x) and x >= 0


def require_columns(rows, colunas, nome):
    if not rows:
        raise InvalidData([f"{nome}: arquivo sem linhas de dados"])
    ausentes = [c for c in colunas if c not in rows[0]]
    if ausentes:
        raise InvalidData([f"{nome}: colunas ausentes {ausentes}"])


def raise_if_any(problemas):
    if problemas:
        raise InvalidData(problemas)


def duplicates(chaves):
    return [(chave, vezes) for chave, vezes in sorted(Counter(chaves).items()) if vezes > 1]


def run_problems(r):
    versao, resultado, repeticao = r["versao"], r["resultado"], r["repeticao"].strip()
    if not r["caso"].strip():
        yield "caso vazio"
    if r["modelo"] not in MODELOS:
        yield f"modelo desconhecido {r['modelo']!r}"
    if versao not in EXECUCOES_POR_VERSAO:
        yield f"versao desconhecida {versao!r}"
    if resultado not in RESULTADOS:
        yield f"resultado desconhecido {resultado!r}"
    if resultado == "sucesso" and r["tipo_falha"].strip():
        yield f"sucesso com tipo_falha preenchido ({r['tipo_falha']!r})"
    if not repeticao.isdigit():
        yield f"repeticao inválida {r['repeticao']!r}"
    elif versao in EXECUCOES_POR_VERSAO and not 1 <= int(repeticao) <= EXECUCOES_POR_VERSAO[versao]:
        yield f"repeticao {repeticao} fora de 1 a {EXECUCOES_POR_VERSAO[versao]} para {versao}"
    for campo in CAMPOS_NUMERICOS:
        if not is_blank_or_non_negative(r[campo]):
            yield f"{campo} inválido {r[campo]!r}"


def design_problems(rows):
    contagem = Counter((r["caso"].strip(), r["modelo"], r["versao"]) for r in rows)
    grupos = defaultdict(set)
    for r in rows:
        grupos[r["caso"].strip()].add(r["grupo"].strip())
    for caso in sorted(grupos):
        for modelo in MODELOS:
            for versao, esperado in EXECUCOES_POR_VERSAO.items():
                obtido = contagem[(caso, modelo, versao)]
                if obtido != esperado:
                    yield f"caso {caso}, {modelo}: {obtido} execuções de {versao}, esperado {esperado}"
        if len(grupos[caso]) != 1:
            yield f"caso {caso}: grupos divergentes {sorted(grupos[caso])}"
    if len(grupos) != CASOS_ESPERADOS:
        yield f"{len(grupos)} casos distintos, esperado {CASOS_ESPERADOS}"
    casos_por_grupo = Counter(next(iter(g)) for g in grupos.values() if len(g) == 1)
    if len(casos_por_grupo) != GRUPOS_ESPERADOS:
        yield f"{len(casos_por_grupo)} grupos, esperado {GRUPOS_ESPERADOS}"
    for grupo, total in sorted(casos_por_grupo.items()):
        if total != CASOS_POR_GRUPO:
            yield f"grupo {grupo!r}: {total} casos, esperado {CASOS_POR_GRUPO}"


def validate_runs(rows):
    require_columns(rows, EXECUCOES_COLUMNS, "execuções")
    problemas = [f"linha {linha}: {p}" for linha, r in enumerate(rows, start=2) for p in run_problems(r)]
    problemas += [
        f"(caso, modelo, versao, repeticao) duplicado {chave}: {vezes} linhas"
        for chave, vezes in duplicates(run_key(r) for r in rows)
    ]
    raise_if_any(problemas + list(design_problems(rows)))


def validate_criteria(rows, execucoes):
    require_columns(rows, CRITERIOS_COLUMNS, "critérios")
    resultado_da_execucao = {run_key(r): r["resultado"] for r in execucoes}
    chave_do_run = {}
    problemas = []
    for linha, r in enumerate(rows, start=2):
        run_id, chave = r["run_id"].strip(), run_key(r)
        if not run_id:
            problemas.append(f"linha {linha}: run_id vazio")
        if r["resultado"] not in RESULTADOS_CRITERIO:
            problemas.append(f"linha {linha}: resultado de critério desconhecido {r['resultado']!r}")
        if chave not in resultado_da_execucao:
            problemas.append(f"linha {linha}: execução {chave} não existe no arquivo de execuções")
        if chave_do_run.setdefault(run_id, chave) != chave:
            problemas.append(f"linha {linha}: run_id {run_id!r} associado a duas execuções")
    problemas += [
        f"(run_id, criterio_id) duplicado {chave}: {vezes} linhas"
        for chave, vezes in duplicates((r["run_id"].strip(), r["criterio_id"].strip()) for r in rows)
    ]
    faltantes = set(resultado_da_execucao) - set(chave_do_run.values())
    if faltantes:
        problemas.append(f"{len(faltantes)} execuções sem nenhum critério, por exemplo {min(faltantes)}")
    raise_if_any(problemas)
    reprovadas = {run_key(r) for r in rows if r["resultado"] == "nao_atende"}
    return [
        f"execução {chave}: resultado {resultado!r} incoerente com os critérios"
        f" (algum não atende: {chave in reprovadas})"
        for chave, resultado in sorted(resultado_da_execucao.items())
        if resultado in RESULTADOS_VALIDOS and (resultado == "falha") != (chave in reprovadas)
    ]


def validate_agreement(rows, execucoes, criterios=None):
    nome = "concordância geral"
    require_columns(rows, CONCORDANCIA_GERAL_COLUMNS, nome)
    problemas = [
        f"{nome}: run_id duplicado {run_id!r}: {vezes} linhas"
        for run_id, vezes in duplicates(r["run_id"].strip() for r in rows)
    ]
    avisos = []
    for linha, r in enumerate(rows, start=2):
        if r["modelo"] not in MODELOS:
            problemas.append(f"{nome}, linha {linha}: modelo desconhecido {r['modelo']!r}")
        problemas += [
            f"{nome}, linha {linha}: {campo} fora da escala: {r[campo]!r}"
            for campo in AVALIADORES
            if r[campo] and r[campo] not in RESULTADOS
        ]
        if r["avaliador2"] and not r["avaliador1"]:
            avisos.append(f"{nome}, linha {linha}: avaliador 2 sem avaliador 1 em {r['run_id']!r}")
        if not r["juiz"]:
            avisos.append(f"{nome}, linha {linha}: execução {r['run_id']!r} sem veredito do juiz")
    if criterios is not None:
        problemas += judge_mismatches(rows, execucoes, criterios, nome)
    raise_if_any(problemas)
    for avaliador, esperado in ((1, AMOSTRA_AVALIADOR1), (2, AMOSTRA_AVALIADOR2)):
        julgadas = sum(bool(r[f"avaliador{avaliador}"]) for r in rows)
        if julgadas != esperado:
            avisos.append(f"avaliador {avaliador} julgou {julgadas} execuções, esperado {esperado}")
    return avisos


def judge_mismatches(rows, execucoes, criterios, nome):
    chave_do_run = {r["run_id"].strip(): run_key(r) for r in criterios}
    resultado = {run_key(r): r["resultado"] for r in execucoes}
    for linha, r in enumerate(rows, start=2):
        chave = chave_do_run.get(r["run_id"].strip())
        if chave is None:
            yield f"{nome}, linha {linha}: run_id {r['run_id']!r} ausente do arquivo de critérios"
        elif r["juiz"] and resultado[chave] != r["juiz"]:
            yield f"{nome}, linha {linha}: juiz {r['juiz']!r} difere do resultado {resultado[chave]!r} em {chave}"


def validate_criteria_agreement(rows, concordancia_geral):
    nome = "concordância por critério"
    require_columns(rows, CONCORDANCIA_CRITERIOS_COLUMNS, nome)
    amostra = {r["run_id"].strip() for r in concordancia_geral}
    problemas = []
    for linha, r in enumerate(rows, start=2):
        if r["run_id"].strip() not in amostra:
            problemas.append(f"{nome}, linha {linha}: run_id {r['run_id']!r} fora da amostra da concordância geral")
        problemas += [
            f"{nome}, linha {linha}: {campo} fora da escala: {r[campo]!r}"
            for campo in AVALIADORES
            if r[campo] and r[campo] not in RESULTADOS_CRITERIO
        ]
    problemas += [
        f"{nome}: (run_id, criterio_id) duplicado {chave}: {vezes} linhas"
        for chave, vezes in duplicates((r["run_id"].strip(), r["criterio_id"].strip()) for r in rows)
    ]
    raise_if_any(problemas)
