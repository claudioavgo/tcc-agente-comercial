import sqlite3
from contextlib import closing
from pathlib import Path

HUMANOS = "avaliador IN (1, 2)"


def write_public_copy(source, target):
    target = Path(target)
    if target.exists():
        raise FileExistsError(f"{target} já existe")
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(f"{Path(source).resolve().as_uri()}?mode=ro", uri=True)) as con:
        con.execute("VACUUM INTO ?", (str(target),))
    with closing(sqlite3.connect(target)) as con:
        con.execute("PRAGMA secure_delete = ON")
        with con:
            removidos = con.execute(
                f"UPDATE julgamentos SET evidencia = NULL WHERE {HUMANOS} AND evidencia IS NOT NULL"
            ).rowcount
            removidos += con.execute(
                f"UPDATE julgamentos_gerais SET observacao = NULL WHERE {HUMANOS} AND observacao IS NOT NULL"
            ).rowcount
        con.execute("VACUUM")
    return removidos
