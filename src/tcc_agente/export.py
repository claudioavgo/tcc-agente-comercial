import csv
import sqlite3
from pathlib import Path

EXECUCOES_COLUMNS = ["caso", "grupo", "modelo", "versao", "repeticao", "resultado", "tipo_falha", "tempo_s", "tokens", "custo_usd"]
SEGUNDO_COLUMNS = ["run_id", "caso", "modelo", "repeticao", "avaliador1", "avaliador2"]


def execucoes_rows(con):
    return con.execute(
        "SELECT r.caso_id, r.grupo, r.modelo_agente, r.versao, r.repeticao, g.resultado, g.tipo_falha,"
        " r.tempo_resposta_total_ms, COALESCE(r.tokens_in, 0) + COALESCE(r.tokens_out, 0), r.custo_usd"
        " FROM runs r JOIN julgamentos_gerais g ON g.run_id = r.id AND g.avaliador = 1"
        " WHERE r.conjunto = 'final'"
        " ORDER BY r.caso_id, r.modelo_agente, r.versao, r.repeticao"
    ).fetchall()


def segundo_rows(con):
    return con.execute(
        "SELECT r.id, r.caso_id, r.modelo_agente, r.repeticao, g1.resultado, g2.resultado"
        " FROM amostra_avaliador2 a JOIN runs r ON r.id = a.run_id"
        " LEFT JOIN julgamentos_gerais g1 ON g1.run_id = r.id AND g1.avaliador = 1"
        " LEFT JOIN julgamentos_gerais g2 ON g2.run_id = r.id AND g2.avaliador = 2"
        " ORDER BY r.id"
    ).fetchall()


def seconds(ms):
    return "" if ms is None else f"{ms / 1000:.3f}"


def main(db_path, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    try:
        execucoes = execucoes_rows(con)
        segundo = segundo_rows(con)
        total_final = con.execute("SELECT COUNT(*) FROM runs WHERE conjunto = 'final'").fetchone()[0]
    finally:
        con.close()

    with open(out / "execucoes.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(EXECUCOES_COLUMNS)
        for caso, grupo, modelo, versao, rep, resultado, tipo, ms, tokens, custo in execucoes:
            writer.writerow([caso, grupo, modelo, versao, rep, resultado, tipo or "", seconds(ms), tokens,
                             "" if custo is None else custo])

    with open(out / "segundo-avaliador.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(SEGUNDO_COLUMNS)
        for row in segundo:
            writer.writerow(["" if v is None else v for v in row])

    report = {
        "execucoes_exportadas": len(execucoes),
        "execucoes_finais": total_final,
        "sem_julgamento_avaliador1": total_final - len(execucoes),
        "falhas_sem_tipo": sum(1 for r in execucoes if r[5] == "falha" and not r[6]),
        "amostra_avaliador2": len(segundo),
        "amostra_sem_avaliador1": sum(1 for r in segundo if r[4] is None),
        "amostra_sem_avaliador2": sum(1 for r in segundo if r[5] is None),
    }
    print(
        f"execucoes.csv: {report['execucoes_exportadas']} de {report['execucoes_finais']} execuções finais"
        f" ({report['sem_julgamento_avaliador1']} sem julgamento do avaliador 1,"
        f" {report['falhas_sem_tipo']} falhas sem tipo)"
    )
    print(
        f"segundo-avaliador.csv: {report['amostra_avaliador2']} execuções sorteadas"
        f" ({report['amostra_sem_avaliador1']} sem avaliador 1, {report['amostra_sem_avaliador2']} sem avaliador 2)"
    )
    return report
