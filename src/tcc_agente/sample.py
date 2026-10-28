import random
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone


class SampleExistsError(RuntimeError):
    pass


def eligible_runs(con):
    rows = con.execute(
        "SELECT id, modelo_agente FROM runs"
        " WHERE conjunto = 'final' AND versao = 'completo' AND status = 'concluida'"
        " ORDER BY id"
    ).fetchall()
    by_model = defaultdict(list)
    for run_id, modelo in rows:
        by_model[modelo].append(run_id)
    return dict(sorted(by_model.items()))


def allocate(sizes, n, rng):
    total = sum(sizes.values())
    if n > total:
        raise ValueError(f"amostra de {n} maior que as {total} execuções elegíveis")
    quotas = {m: n * size // total for m, size in sizes.items()}
    remaining = n - sum(quotas.values())
    order = sorted(sizes, key=lambda m: (-(n * sizes[m] % total), rng.random()))
    for modelo in order:
        if remaining == 0:
            break
        if quotas[modelo] < sizes[modelo]:
            quotas[modelo] += 1
            remaining -= 1
    return quotas


def draw(db_path, n=15, semente=None, force=False):
    if semente is None:
        raise ValueError("informe a semente do sorteio")
    con = sqlite3.connect(db_path)
    try:
        existing = con.execute("SELECT COUNT(*) FROM amostra_avaliador2").fetchone()[0]
        if existing and not force:
            raise SampleExistsError(
                f"já existe uma amostra com {existing} execuções; use force=True para sortear de novo"
            )
        by_model = eligible_runs(con)
        rng = random.Random(semente)
        quotas = allocate({m: len(ids) for m, ids in by_model.items()}, n, rng)
        chosen = []
        for modelo, ids in by_model.items():
            chosen.extend(rng.sample(ids, quotas[modelo]))
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with con:
            con.execute("DELETE FROM amostra_avaliador2")
            con.executemany(
                "INSERT INTO amostra_avaliador2(run_id, semente, sorteado_em) VALUES (?,?,?)",
                [(run_id, semente, now) for run_id in sorted(chosen)],
            )
        return sorted(chosen)
    finally:
        con.close()
