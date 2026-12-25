import random
import sqlite3
from collections import defaultdict
from contextlib import closing

from ..clock import now_iso
from ..errors import ExpectedError

SEMENTE_PADRAO = 20261028
AMOSTRAS = {1: "amostra_avaliador1", 2: "amostra_avaliador2"}


class SampleError(ExpectedError):
    pass


def ensure_tables(con):
    for table in AMOSTRAS.values():
        con.execute(f"CREATE TABLE IF NOT EXISTS {table}(run_id TEXT PRIMARY KEY, semente INT, sorteado_em TEXT)")


def eligible_runs(con):
    by_stratum = defaultdict(list)
    for run_id, modelo, versao in con.execute(
        "SELECT id, modelo_agente, versao FROM runs WHERE conjunto = 'final' AND status = 'concluida' ORDER BY id"
    ):
        by_stratum[(modelo, versao)].append(run_id)
    return dict(sorted(by_stratum.items()))


def allocate(sizes, n, rng):
    total = sum(sizes.values())
    if n > total:
        raise SampleError(f"amostra de {n} maior que as {total} execuções elegíveis")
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
    return {stratum: sorted(rng.sample(ids, quotas[stratum])) for stratum, ids in by_stratum.items()}


def flatten(by_stratum):
    return sorted(run_id for ids in by_stratum.values() for run_id in ids)


def draw(db_path, n=30, n2=15, semente=SEMENTE_PADRAO, force=False):
    if semente is None:
        raise SampleError("informe a semente do sorteio")
    if n2 > n:
        raise SampleError("a amostra do avaliador 2 precisa caber na do avaliador 1")
    with closing(sqlite3.connect(db_path)) as con, con:
        ensure_tables(con)
        existing = sum(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in AMOSTRAS.values())
        if existing and not force:
            raise SampleError("já existe uma amostra sorteada; use --forcar para sortear de novo")
        rng = random.Random(semente)
        primeira = stratified(eligible_runs(con), n, rng)
        segunda = stratified({s: ids for s, ids in primeira.items() if ids}, n2, rng)
        amostras = {1: flatten(primeira), 2: flatten(segunda)}
        agora = now_iso()
        for avaliador, table in AMOSTRAS.items():
            con.execute(f"DELETE FROM {table}")
            con.executemany(
                f"INSERT INTO {table}(run_id, semente, sorteado_em) VALUES (?,?,?)",
                [(run_id, semente, agora) for run_id in amostras[avaliador]],
            )
    return amostras[1], amostras[2]
