import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from . import db

HUMANOS = "avaliador IN (1, 2)"


def remove_free_text(path):
    with closing(sqlite3.connect(path)) as con:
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


def write_public_copy(source, target):
    target = Path(target)
    if target.exists():
        raise FileExistsError(f"{target} já existe")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as pasta:
        copia = Path(pasta) / target.name
        with db.read_session(source) as con:
            con.execute("VACUUM INTO ?", (str(copia),))
        removidos = remove_free_text(copia)
        copia.rename(target)
    return removidos
