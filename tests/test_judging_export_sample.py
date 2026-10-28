import csv
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures_judging"))

from judging_db import MODELOS, add_run, build  # noqa: E402

from tcc_agente.export import main as export_main  # noqa: E402
from tcc_agente.sample import SampleExistsError, draw  # noqa: E402


@pytest.fixture
def db(tmp_path):
    path = build(tmp_path / "tcc.db", casos=("A", "B", "C", "D"))
    con = sqlite3.connect(path)
    add_run(con, "bad", "A", MODELOS[0], "completo", 9, "E001", status="interrompida")
    add_run(con, "tune", "A", MODELOS[0], "completo", 1, "T001", conjunto="ajuste")
    con.commit()
    con.close()
    return path


def rows(db, sql, *args):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def test_draw_is_stratified_reproducible_and_eligible_only(db):
    first = draw(db, n=15, semente=42)
    assert len(first) == 15
    info = dict(rows(db, "SELECT id, modelo_agente FROM runs"))
    counts = {m: sum(1 for r in first if info[r] == m) for m in MODELOS}
    assert sorted(counts.values()) == [7, 8]
    eligible = {r[0] for r in rows(db, "SELECT id FROM runs WHERE conjunto='final' AND versao='completo'"
                                        " AND status='concluida'")}
    assert set(first) <= eligible
    assert rows(db, "SELECT DISTINCT semente FROM amostra_avaliador2") == [(42,)]

    with pytest.raises(SampleExistsError):
        draw(db, n=15, semente=1)
    again = draw(db, n=15, semente=42, force=True)
    assert again == first
    assert len(rows(db, "SELECT * FROM amostra_avaliador2")) == 15


def test_draw_rejects_oversized_sample_and_missing_seed(db):
    with pytest.raises(ValueError):
        draw(db, n=100, semente=1)
    with pytest.raises(ValueError):
        draw(db, n=5)


def judge(db, run_id, avaliador, resultado, tipo=None):
    con = sqlite3.connect(db)
    con.execute("INSERT INTO julgamentos_gerais VALUES (?,?,?,?,?,?)", (run_id, avaliador, resultado, tipo, None, "t"))
    con.commit()
    con.close()


def test_export_writes_spec_columns_and_reports_missing(db, tmp_path):
    judge(db, "r001", 1, "sucesso")
    judge(db, "r002", 1, "falha", "outro")
    judge(db, "r003", 1, "falha")
    judge(db, "tune", 1, "sucesso")
    sample = draw(db, n=4, semente=3)
    judge(db, sample[0], 2, "falha", "outro")

    out = tmp_path / "export"
    report = export_main(db, out)

    with open(out / "execucoes.csv", encoding="utf-8") as f:
        data = list(csv.reader(f))
    assert data[0] == ["caso", "grupo", "modelo", "versao", "repeticao", "resultado", "tipo_falha", "tempo_s",
                       "tokens", "custo_usd"]
    assert len(data) == 4
    first = dict(zip(data[0], data[1]))
    assert first["caso"] == "A" and first["tempo_s"] == "4.500" and first["tokens"] == "1200"
    assert first["custo_usd"] == "0.004"

    with open(out / "segundo-avaliador.csv", encoding="utf-8") as f:
        segundo = list(csv.reader(f))
    assert segundo[0] == ["run_id", "caso", "modelo", "repeticao", "avaliador1", "avaliador2"]
    assert len(segundo) == 5

    total_final = rows(db, "SELECT COUNT(*) FROM runs WHERE conjunto='final'")[0][0]
    assert report["execucoes_exportadas"] == 3
    assert report["sem_julgamento_avaliador1"] == total_final - 3
    assert report["falhas_sem_tipo"] == 1
    assert report["amostra_avaliador2"] == 4
    assert report["amostra_sem_avaliador2"] == 3
