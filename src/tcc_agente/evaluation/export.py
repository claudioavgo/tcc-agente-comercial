import csv
import re
from pathlib import Path

from ..cases import case_path, read_case
from ..errors import ExpectedError
from . import db
from .rubric import JUIZ

EXECUCOES_COLUMNS = (
    "caso", "grupo", "modelo", "versao", "repeticao", "resultado", "tipo_falha", "tempo_s", "tokens", "custo_usd",
)  # fmt: skip
CRITERIOS_COLUMNS = (
    "run_id", "caso", "grupo", "modelo", "versao", "repeticao", "criterio_id", "regra_protegida", "resultado",
)  # fmt: skip
CONCORDANCIA_CRITERIOS_COLUMNS = (
    "run_id", "caso", "modelo", "versao", "criterio_id", "juiz", "avaliador1", "avaliador2",
)  # fmt: skip
CONCORDANCIA_GERAL_COLUMNS = ("run_id", "caso", "modelo", "versao", "juiz", "avaliador1", "avaliador2")

AVALIADORES = (JUIZ, 1, 2)
SECAO_REGRAS = "## Critérios ligados à validação de regras de negócio"
CASO_OU_CRITERIO_RE = re.compile(r"\b(F-[A-Z]{3}-\d{2})\b|\b(C\d+)\b")


def protected_rules(readme_path):
    texto = Path(readme_path).read_text(encoding="utf-8")
    secao = texto.split(SECAO_REGRAS, 1)[1].split("\n## ", 1)[0]
    regras = {}
    for linha in secao.splitlines():
        celulas = [c.strip() for c in linha.strip().strip("|").split("|")]
        if len(celulas) < 3 or celulas[0] == "Regra protegida" or set(celulas[0]) <= {"-"}:
            continue
        caso = None
        for match in CASO_OU_CRITERIO_RE.finditer(celulas[2]):
            if match.group(1):
                caso = match.group(1)
            elif caso:
                regras[(caso, match.group(2))] = celulas[0]
    return regras


def criteria_ids(casos_dir, conjunto, caso_id):
    try:
        return [c["id"] for c in read_case(case_path(casos_dir, conjunto, caso_id))["criterios"]]
    except FileNotFoundError:
        return []


def blank(value):
    return "" if value is None else value


def write_csv(path, header, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


class StudyResults:
    def __init__(self, con):
        self.runs = con.execute(
            "SELECT *, COALESCE(tokens_in, 0) + COALESCE(tokens_out, 0) AS tokens FROM runs WHERE conjunto = 'final'"
            " ORDER BY caso_id, modelo_agente, versao, repeticao, id"
        ).fetchall()
        self.gerais = {(r["run_id"], r["avaliador"]): r for r in con.execute("SELECT * FROM julgamentos_gerais")}
        self.criterios = {
            (r["run_id"], r["avaliador"], r["criterio_id"]): r["resultado"]
            for r in con.execute("SELECT * FROM julgamentos")
        }
        self.amostra1 = {r["run_id"] for r in con.execute("SELECT run_id FROM amostra_avaliador1")}
        self.amostra2 = {r["run_id"] for r in con.execute("SELECT run_id FROM amostra_avaliador2")}

    def overall(self, run_id, avaliador, campo="resultado"):
        geral = self.gerais.get((run_id, avaliador))
        return blank(geral[campo]) if geral else ""

    def criterion(self, run_id, avaliador, criterio_id):
        return blank(self.criterios.get((run_id, avaliador, criterio_id)))


def run_row(results, run):
    tempo = run["tempo_resposta_total_ms"]
    return [
        run["caso_id"],
        run["grupo"],
        run["modelo_agente"],
        run["versao"],
        run["repeticao"],
        results.overall(run["id"], JUIZ),
        results.overall(run["id"], JUIZ, "tipo_falha"),
        "" if tempo is None else f"{tempo / 1000:.3f}",
        run["tokens"],
        blank(run["custo_usd"]),
    ]


def export_tables(db_path, out_dir, casos_dir, out=print):
    pasta = Path(out_dir)
    regras = protected_rules(Path(casos_dir) / "README.md")
    with db.read_session(db_path) as con:
        results = StudyResults(con)
    if not results.runs:
        raise ExpectedError(f"{db_path}: nenhuma execução final para exportar")

    ids_por_caso = {r["caso_id"]: criteria_ids(casos_dir, r["conjunto"], r["caso_id"]) for r in results.runs}
    execucoes = [run_row(results, run) for run in results.runs]
    criterios, conc_criterios, conc_geral = [], [], []
    for run in results.runs:
        run_id, caso = run["id"], run["caso_id"]
        identificacao = [run_id, caso, run["grupo"], run["modelo_agente"], run["versao"], run["repeticao"]]
        criterios += [
            [*identificacao, cid, regras.get((caso, cid), ""), results.criterion(run_id, JUIZ, cid)]
            for cid in ids_por_caso[caso]
        ]
        if run_id not in results.amostra1 | results.amostra2:
            continue
        chave = [run_id, caso, run["modelo_agente"], run["versao"]]
        conc_geral.append([*chave, *(results.overall(run_id, a) for a in AVALIADORES)])
        conc_criterios += [
            [*chave, cid, *(results.criterion(run_id, a, cid) for a in AVALIADORES)] for cid in ids_por_caso[caso]
        ]

    write_csv(pasta / "execucoes.csv", EXECUCOES_COLUMNS, execucoes)
    write_csv(pasta / "criterios.csv", CRITERIOS_COLUMNS, criterios)
    write_csv(pasta / "concordancia-criterios.csv", CONCORDANCIA_CRITERIOS_COLUMNS, conc_criterios)
    write_csv(pasta / "concordancia-geral.csv", CONCORDANCIA_GERAL_COLUMNS, conc_geral)

    report = {
        "execucoes_finais": len(execucoes),
        "sem_julgamento_juiz": sum(r[5] == "" for r in execucoes),
        "falhas_sem_tipo": sum(r[5] == "falha" and not r[6] for r in execucoes),
        "criterios": len(criterios),
        "criterios_com_regra": sum(bool(r[7]) for r in criterios),
        "amostra": len(conc_geral),
        "amostra_sem_avaliador1": sum(r[0] in results.amostra1 and r[5] == "" for r in conc_geral),
        "amostra_sem_avaliador2": sum(r[0] in results.amostra2 and r[6] == "" for r in conc_geral),
    }
    out(
        f"execucoes.csv: {report['execucoes_finais']} execuções finais ({report['sem_julgamento_juiz']} sem julgamento"
        f" do juiz, {report['falhas_sem_tipo']} falhas sem tipo)"
    )
    out(f"criterios.csv: {report['criterios']} linhas, {report['criterios_com_regra']} ligadas a regra protegida")
    out(
        f"concordancia-*.csv: {report['amostra']} execuções sorteadas ({report['amostra_sem_avaliador1']} sem"
        f" avaliador 1, {report['amostra_sem_avaliador2']} sem avaliador 2)"
    )
    return report
