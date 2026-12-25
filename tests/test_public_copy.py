import sqlite3
from contextlib import closing

import pytest

from tcc_agente.evaluation import db
from tcc_agente.evaluation.public_copy import write_public_copy

TEXTO_LIVRE = "comentário pessoal do avaliador"


@pytest.fixture
def banco(tmp_path):
    path = tmp_path / "tcc.db"
    with db.session(path) as con, con:
        for avaliador in (0, 1, 2):
            con.execute(
                "INSERT INTO julgamentos VALUES ('r1', ?, 'C1', 'atende', ?, '2026-10-28')", (avaliador, TEXTO_LIVRE)
            )
            con.execute(
                "INSERT INTO julgamentos_gerais VALUES ('r1', ?, 'sucesso', NULL, ?, '2026-10-28')",
                (avaliador, TEXTO_LIVRE),
            )
    return path


def ratings(path):
    with closing(sqlite3.connect(path)) as con:
        return (
            con.execute("SELECT avaliador, resultado, evidencia FROM julgamentos ORDER BY avaliador").fetchall(),
            con.execute(
                "SELECT avaliador, resultado, observacao FROM julgamentos_gerais ORDER BY avaliador"
            ).fetchall(),
        )


def test_removes_only_the_free_text_of_the_human_raters(banco, tmp_path):
    destino = tmp_path / "publico" / "tcc.db"
    assert write_public_copy(banco, destino) == 4
    criterios, gerais = ratings(destino)
    assert criterios == [(0, "atende", TEXTO_LIVRE), (1, "atende", None), (2, "atende", None)]
    assert gerais == [(0, "sucesso", TEXTO_LIVRE), (1, "sucesso", None), (2, "sucesso", None)]
    assert destino.read_bytes().count(TEXTO_LIVRE.encode()) == 2


def test_leaves_the_source_untouched_and_never_overwrites(banco, tmp_path):
    antes = ratings(banco)
    write_public_copy(banco, tmp_path / "copia.db")
    assert ratings(banco) == antes
    with pytest.raises(FileExistsError):
        write_public_copy(banco, tmp_path / "copia.db")


def test_a_failed_copy_leaves_no_file_behind(banco, tmp_path):
    with db.session(banco) as con, con:
        con.execute("DROP TABLE julgamentos_gerais")
    destino = tmp_path / "publico" / "tcc.db"
    with pytest.raises(sqlite3.OperationalError):
        write_public_copy(banco, destino)
    assert list(destino.parent.iterdir()) == []
