import csv
import re
import sqlite3
from pathlib import Path

from .judge_app import load_case

EXECUCOES_COLUMNS = ["caso", "grupo", "modelo", "versao", "repeticao", "resultado", "tipo_falha", "tempo_s", "tokens", "custo_usd"]
CRITERIOS_COLUMNS = ["run_id", "caso", "grupo", "modelo", "versao", "repeticao", "criterio_id", "regra_protegida", "resultado"]
CONCORDANCIA_CRITERIOS_COLUMNS = ["run_id", "caso", "modelo", "versao", "criterio_id", "juiz", "avaliador1", "avaliador2"]
CONCORDANCIA_GERAL_COLUMNS = ["run_id", "caso", "modelo", "versao", "juiz", "avaliador1", "avaliador2"]

JUIZ = 0
SECAO_REGRAS = "## Critérios ligados à validação de regras de negócio"
TOKEN_RE = re.compile(r"\b(F-[A-Z]{3}-\d{2})\b|\b(C\d+)\b")


def protected_rules(readme_path):
    texto = Path(readme_path).read_text(encoding="utf-8")
    inicio = texto.index(SECAO_REGRAS)
    fim = texto.find("\n## ", inicio + len(SECAO_REGRAS))
    regras = {}
    for linha in texto[inicio:fim if fim >= 0 else None].splitlines():
        celulas = [c.strip() for c in linha.strip().strip("|").split("|")]
        if len(celulas) < 3 or celulas[0] in ("Regra protegida", "") or set(celulas[0]) <= {"-"}:
            continue
        caso = None
        for match in TOKEN_RE.finditer(celulas[2]):
            if match.group(1):
                caso = match.group(1)
            elif caso:
                regras[(caso, match.group(2))] = celulas[0]
    return regras


def final_runs(con):
    return con.execute(
        "SELECT id, caso_id, conjunto, grupo, modelo_agente, versao, repeticao, tempo_resposta_total_ms,"
        " COALESCE(tokens_in, 0) + COALESCE(tokens_out, 0), custo_usd"
        " FROM runs WHERE conjunto = 'final'"
        " ORDER BY caso_id, modelo_agente, versao, repeticao, id"
    ).fetchall()


def overall_by_rater(con):
    return {
        (run_id, avaliador): (resultado, tipo)
        for run_id, avaliador, resultado, tipo in con.execute(
            "SELECT run_id, avaliador, resultado, tipo_falha FROM julgamentos_gerais"
        )
    }


def criteria_by_rater(con):
    return {
        (run_id, avaliador, cid): resultado
        for run_id, avaliador, cid, resultado in con.execute(
            "SELECT run_id, avaliador, criterio_id, resultado FROM julgamentos"
        )
    }


def criteria_ids(casos_dir, conjunto, caso_id, cache):
    if caso_id not in cache:
        case, _ = load_case(casos_dir, conjunto, caso_id)
        cache[caso_id] = [c["id"] for c in case["criterios"]] if case else []
    return cache[caso_id]


def sample_ids(con, table):
    try:
        return {r[0] for r in con.execute(f"SELECT run_id FROM {table}")}
    except sqlite3.OperationalError:
        return set()


def seconds(ms):
    return "" if ms is None else f"{ms / 1000:.3f}"


def blank(value):
    return "" if value is None else value


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def main(db_path, out_dir, casos_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    regras = protected_rules(Path(casos_dir) / "README.md")
    con = sqlite3.connect(db_path)
    try:
        runs = final_runs(con)
        gerais = overall_by_rater(con)
        criterios = criteria_by_rater(con)
        amostra1 = sample_ids(con, "amostra_avaliador1")
        amostra2 = sample_ids(con, "amostra_avaliador2")
    finally:
        con.close()

    cache = {}
    execucoes, por_criterio, conc_criterios, conc_geral = [], [], [], []
    for run_id, caso, conjunto, grupo, modelo, versao, rep, ms, tokens, custo in runs:
        resultado, tipo = gerais.get((run_id, JUIZ), (None, None))
        execucoes.append([caso, grupo, modelo, versao, rep, blank(resultado), blank(tipo), seconds(ms), tokens,
                          blank(custo)])
        ids = criteria_ids(casos_dir, conjunto, caso, cache)
        for cid in ids:
            por_criterio.append([run_id, caso, grupo, modelo, versao, rep, cid, regras.get((caso, cid), ""),
                                 blank(criterios.get((run_id, JUIZ, cid)))])
        if run_id not in amostra1 | amostra2:
            continue
        conc_geral.append([run_id, caso, modelo, versao]
                          + [blank(gerais.get((run_id, a), (None,))[0]) for a in (JUIZ, 1, 2)])
        for cid in ids:
            conc_criterios.append([run_id, caso, modelo, versao, cid]
                                  + [blank(criterios.get((run_id, a, cid))) for a in (JUIZ, 1, 2)])

    write_csv(out / "execucoes.csv", EXECUCOES_COLUMNS, execucoes)
    write_csv(out / "criterios.csv", CRITERIOS_COLUMNS, por_criterio)
    write_csv(out / "concordancia-criterios.csv", CONCORDANCIA_CRITERIOS_COLUMNS, conc_criterios)
    write_csv(out / "concordancia-geral.csv", CONCORDANCIA_GERAL_COLUMNS, conc_geral)

    report = {
        "execucoes_finais": len(execucoes),
        "sem_julgamento_juiz": sum(1 for r in execucoes if r[5] == ""),
        "falhas_sem_tipo": sum(1 for r in execucoes if r[5] == "falha" and not r[6]),
        "criterios": len(por_criterio),
        "criterios_com_regra": sum(1 for r in por_criterio if r[7]),
        "amostra": len(conc_geral),
        "amostra_sem_avaliador1": sum(1 for r in conc_geral if r[0] in amostra1 and r[5] == ""),
        "amostra_sem_avaliador2": sum(1 for r in conc_geral if r[0] in amostra2 and r[6] == ""),
    }
    print(f"execucoes.csv: {report['execucoes_finais']} execuções finais ({report['sem_julgamento_juiz']} sem julgamento"
          f" do juiz, {report['falhas_sem_tipo']} falhas sem tipo)")
    print(f"criterios.csv: {report['criterios']} linhas, {report['criterios_com_regra']} ligadas a regra protegida")
    print(f"concordancia-*.csv: {report['amostra']} execuções sorteadas ({report['amostra_sem_avaliador1']} sem"
          f" avaliador 1, {report['amostra_sem_avaliador2']} sem avaliador 2)")
    return report
