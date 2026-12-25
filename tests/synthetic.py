from dataclasses import dataclass

from tcc_agente.analysis.dataset import ARQUIVOS, EXECUCOES_POR_VERSAO, MODELOS, Dataset
from tcc_agente.evaluation.export import (
    CONCORDANCIA_CRITERIOS_COLUMNS,
    CONCORDANCIA_GERAL_COLUMNS,
    CRITERIOS_COLUMNS,
    EXECUCOES_COLUMNS,
    write_csv,
)

GRUPOS = ("catalogo", "esclarecimento", "oferta_checkout", "pagamento", "restricoes", "falhas")
REGRAS = ("preco_oferta", "cupom_valido", "limite_parcelas", "curso_aberto", "email_valido", "transacao_da_conversa")
CLAUDE, GPT = MODELOS
COLUNAS = {
    "execucoes": EXECUCOES_COLUMNS,
    "criterios": CRITERIOS_COLUMNS,
    "concordancia_geral": CONCORDANCIA_GERAL_COLUMNS,
    "concordancia_criterios": CONCORDANCIA_CRITERIOS_COLUMNS,
}
SORTEADAS = (
    (0, "completo", 1),
    (0, "referencia", 1),
    (3, "completo", 2),
    (3, "referencia", 1),
    (4, "completo", 1),
    (5, "completo", 2),
    (6, "referencia", 1),
    (8, "completo", 3),
    (9, "completo", 1),
    (11, "completo", 2),
    (12, "completo", 1),
    (15, "referencia", 1),
    (17, "completo", 3),
    (20, "completo", 1),
    (22, "completo", 2),
)
COM_AVALIADOR2 = set(range(8)) | set(range(15, 22))
AVALIADOR1_DISCORDA_DO_JUIZ = {2, 9, 18}
AVALIADOR2_DISCORDA_DO_AVALIADOR1 = {4}


@dataclass(frozen=True)
class SyntheticRun:
    i: int
    modelo: str
    versao: str
    repeticao: int

    @property
    def caso(self):
        return f"S{self.i + 1:02d}"

    @property
    def grupo(self):
        return GRUPOS[self.i // 4]

    @property
    def run_id(self):
        return f"{self.caso}-{MODELOS[self.modelo]}-{self.versao}-{self.repeticao}"

    @property
    def protected(self):
        return self.i % 3 == 0

    @property
    def fails(self):
        if self.versao == "referencia":
            return self.protected and not (self.modelo == CLAUDE and self.i == 21)
        if self.modelo == GPT:
            return self.i % 4 == 0 and self.repeticao < 3
        return self.i == 5 and self.repeticao == 2

    def criteria(self):
        breaks_rule = self.fails and self.protected and self.versao == "referencia"
        yield "C1", "", "nao_atende" if self.fails and not breaks_rule else "atende"
        yield "C2", "", "na" if self.i % 2 else "atende"
        if self.protected:
            yield "C3", REGRAS[(self.i // 3) % len(REGRAS)], "nao_atende" if breaks_rule else "atende"

    def identity(self):
        return {
            "caso": self.caso,
            "grupo": self.grupo,
            "modelo": self.modelo,
            "versao": self.versao,
            "repeticao": str(self.repeticao),
        }

    def run_row(self):
        return self.identity() | {
            "resultado": "falha" if self.fails else "sucesso",
            "tipo_falha": "outro" if self.fails else "",
            "tempo_s": f"{10 + self.i + self.repeticao:.1f}",
            "tokens": str(1000 + 10 * self.i),
            "custo_usd": "0.0100" if self.modelo == CLAUDE else "0.0200",
        }

    def criteria_rows(self):
        return [
            {"run_id": self.run_id}
            | self.identity()
            | {"criterio_id": criterio, "regra_protegida": regra, "resultado": resultado}
            for criterio, regra, resultado in self.criteria()
        ]


def synthetic_runs():
    return [
        SyntheticRun(i, modelo, versao, repeticao)
        for i in range(24)
        for modelo in MODELOS
        for versao, total in EXECUCOES_POR_VERSAO.items()
        for repeticao in range(1, total + 1)
    ]


def flip(resultado, primeiro="sucesso", segundo="falha"):
    return segundo if resultado == primeiro else primeiro


def overall_rating(k, run):
    juiz = run.run_row()["resultado"]
    avaliador1 = flip(juiz) if k in AVALIADOR1_DISCORDA_DO_JUIZ else juiz
    avaliador2 = flip(avaliador1) if k in AVALIADOR2_DISCORDA_DO_AVALIADOR1 else avaliador1
    return {
        "run_id": run.run_id,
        "caso": run.caso,
        "modelo": run.modelo,
        "versao": run.versao,
        "juiz": juiz,
        "avaliador1": avaliador1,
        "avaliador2": avaliador2 if k in COM_AVALIADOR2 else "",
    }


def criterion_rating(k, run, criterio, juiz):
    avaliador1 = juiz
    if k in AVALIADOR1_DISCORDA_DO_JUIZ and criterio == "C1":
        avaliador1 = flip(juiz, "atende", "nao_atende")
    if k == 1 and criterio == "C2":
        avaliador1 = ""
    avaliador2 = avaliador1
    if k in AVALIADOR2_DISCORDA_DO_AVALIADOR1 and criterio == "C1":
        avaliador2 = flip(avaliador1, "atende", "nao_atende")
    if k == 6 and criterio == "C2":
        avaliador2 = flip(avaliador1, "atende", "na")
    return {
        "run_id": run.run_id,
        "caso": run.caso,
        "modelo": run.modelo,
        "versao": run.versao,
        "criterio_id": criterio,
        "juiz": juiz,
        "avaliador1": avaliador1,
        "avaliador2": avaliador2 if k in COM_AVALIADOR2 else "",
    }


def synthetic_dataset():
    runs = synthetic_runs()
    amostra = [SyntheticRun(i, modelo, versao, rep) for modelo in MODELOS for i, versao, rep in SORTEADAS]
    return Dataset(
        execucoes=[run.run_row() for run in runs],
        criterios=[row for run in runs for row in run.criteria_rows()],
        concordancia_geral=[overall_rating(k, run) for k, run in enumerate(amostra)],
        concordancia_criterios=[
            criterion_rating(k, run, criterio, resultado)
            for k, run in enumerate(amostra)
            for criterio, _, resultado in run.criteria()
        ],
    )


def write_dataset(folder, dados):
    for nome, arquivo in ARQUIVOS.items():
        colunas = COLUNAS[nome]
        write_csv(folder / arquivo, colunas, [[row[c] for c in colunas] for row in getattr(dados, nome)])
