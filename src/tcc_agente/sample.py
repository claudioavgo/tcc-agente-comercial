import random
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone

SEMENTE_PADRAO = 20261028

TABELAS_AMOSTRA = """
CREATE TABLE IF NOT EXISTS amostra_avaliador1(run_id TEXT PRIMARY KEY, semente INT, sorteado_em TEXT);
CREATE TABLE IF NOT EXISTS amostra_avaliador2(run_id TEXT PRIMARY KEY, semente INT, sorteado_em TEXT);
"""


class SampleExistsError(RuntimeError):
    pass


def ensure_tables(con):
    con.executescript(TABELAS_AMOSTRA)


def eligible_runs(con):
    rows = con.execute(
        "SELECT id, modelo_agente, versao FROM runs"
        " WHERE conjunto = 'final' AND status = 'concluida'"
        " ORDER BY id"
    ).fetchall()
    by_stratum = defaultdict(list)
    for run_id, modelo, versao in rows:
        by_stratum[(modelo, versao)].append(run_id)
    return dict(sorted(by_stratum.items()))


def allocate(sizes, n, rng):
    total = sum(sizes.values())
    if n > total:
        raise ValueError(f"amostra de {n} maior que as {total} execuções elegíveis")
    quotas = {s: n * size // total for s, size in sizes.items()}
    remaining = n - sum(quotas.values())
    order = sorted(sizes, key=lambda s: (-(n * sizes[s] % total), rng.random()))
    for stratum in order:
        if remaining == 0:
            break
        if quotas[stratum] < sizes[stratum]:
            quotas[stratum] += 1
            remaining -= 1
    return quotas


def stratified(by_stratum, n, rng):
    quotas = allocate({s: len(ids) for s, ids in by_stratum.items()}, n, rng)
    chosen = {}
    for stratum, ids in by_stratum.items():
        chosen[stratum] = sorted(rng.sample(ids, quotas[stratum]))
    return chosen


def draw(db_path, n=30, n2=15, semente=SEMENTE_PADRAO, force=False):
    if semente is None:
        raise ValueError("informe a semente do sorteio")
    if n2 > n:
        raise ValueError("a amostra do avaliador 2 precisa caber na do avaliador 1")
    con = sqlite3.connect(db_path)
    try:
        ensure_tables(con)
        existing = con.execute(
            "SELECT (SELECT COUNT(*) FROM amostra_avaliador1) + (SELECT COUNT(*) FROM amostra_avaliador2)"
        ).fetchone()[0]
        if existing and not force:
            raise SampleExistsError("já existe uma amostra sorteada; use force=True para sortear de novo")
        rng = random.Random(semente)
        primeira = stratified(eligible_runs(con), n, rng)
        segunda = stratified({s: ids for s, ids in primeira.items() if ids}, n2, rng)
        ids1 = sorted(r for ids in primeira.values() for r in ids)
        ids2 = sorted(r for ids in segunda.values() for r in ids)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with con:
            con.execute("DELETE FROM amostra_avaliador1")
            con.execute("DELETE FROM amostra_avaliador2")
            con.executemany(
                "INSERT INTO amostra_avaliador1(run_id, semente, sorteado_em) VALUES (?,?,?)",
                [(r, semente, now) for r in ids1],
            )
            con.executemany(
                "INSERT INTO amostra_avaliador2(run_id, semente, sorteado_em) VALUES (?,?,?)",
                [(r, semente, now) for r in ids2],
            )
        return ids1, ids2
    finally:
        con.close()
