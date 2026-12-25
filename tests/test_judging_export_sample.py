import csv
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures_judging"))

from judging_db import CASOS_DIR, MODELOS, add_run, build

from tcc_agente.evaluation.export import main as export_main
from tcc_agente.evaluation.export import protected_rules
from tcc_agente.evaluation.sample import SampleExistsError, draw


@pytest.fixture
def db(tmp_path):
    path = build(tmp_path / "tcc.db", casos=("F-PAG-02", "B", "C", "D"))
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


def strata(db, ids):
    info = {r[0]: (r[1], r[2]) for r in rows(db, "SELECT id, modelo_agente, versao FROM runs")}
    counts = {}
    for run_id in ids:
        counts[info[run_id]] = counts.get(info[run_id], 0) + 1
    return counts


def test_draw_is_stratified_nested_reproducible_and_eligible_only(db):
    first, second = draw(db, n=16, n2=8, semente=42)
    assert len(first) == 16 and len(second) == 8
    assert set(second) <= set(first)
    assert strata(db, first) == {(m, v): n for m in MODELOS for v, n in (("completo", 6), ("referencia", 2))}
    assert strata(db, second) == {(m, v): n for m in MODELOS for v, n in (("completo", 3), ("referencia", 1))}
    eligible = {r[0] for r in rows(db, "SELECT id FROM runs WHERE conjunto='final' AND status='concluida'")}
    assert set(first) <= eligible
    assert rows(db, "SELECT DISTINCT semente FROM amostra_avaliador1") == [(42,)]
    assert rows(db, "SELECT DISTINCT semente FROM amostra_avaliador2") == [(42,)]

    with pytest.raises(SampleExistsError):
        draw(db, n=16, n2=8, semente=1)
    assert draw(db, n=16, n2=8, semente=42, force=True) == (first, second)
    assert len(rows(db, "SELECT * FROM amostra_avaliador1")) == 16
    assert len(rows(db, "SELECT * FROM amostra_avaliador2")) == 8


def test_draw_defaults_to_project_seed(db):
    draw(db, n=4, n2=2)
    assert rows(db, "SELECT DISTINCT semente FROM amostra_avaliador1") == [(20261028,)]


def test_draw_rejects_bad_sizes_and_missing_seed(db):
    with pytest.raises(ValueError, match="maior que as"):
        draw(db, n=100, n2=5, semente=1)
    with pytest.raises(ValueError, match="precisa caber"):
        draw(db, n=4, n2=5, semente=1)
    with pytest.raises(ValueError, match="informe a semente"):
        draw(db, n=5, n2=2, semente=None)


def judge(db, run_id, avaliador, resultado, tipo=None, criterios=()):
    con = sqlite3.connect(db)
    con.execute("INSERT INTO julgamentos_gerais VALUES (?,?,?,?,?,?)", (run_id, avaliador, resultado, tipo, None, "t"))
    con.executemany(
        "INSERT INTO julgamentos VALUES (?,?,?,?,?,?)",
        [(run_id, avaliador, cid, res, None, "t") for cid, res in criterios],
    )
    con.commit()
    con.close()


def read_csv(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.reader(f))


def write_readme(casos):
    (casos / "README.md").write_text(
        "# Casos\n\n## Critérios ligados à validação de regras de negócio\n\n"
        "| Regra protegida | Checagem automática | Casos e critérios |\n|---|---|---|\n"
        "| Pagamento só com aprovado | `x` | F-PAG-02 C1, F-XXX-09 C3 (C2 é manual) |\n\n"
        "## Formato\n\n| a | b | F-PAG-02 C2 |\n",
        encoding="utf-8",
    )


@pytest.fixture
def casos(tmp_path):
    dest = tmp_path / "casos"
    shutil.copytree(CASOS_DIR, dest)
    write_readme(dest)
    return dest


def test_protected_rules_parse_readme_section_only(casos):
    assert protected_rules(casos / "README.md") == {
        ("F-PAG-02", "C1"): "Pagamento só com aprovado",
        ("F-XXX-09", "C3"): "Pagamento só com aprovado",
        ("F-XXX-09", "C2"): "Pagamento só com aprovado",
    }


def test_export_uses_judge_for_all_runs_and_criteria(db, casos, tmp_path):
    judge(db, "r001", 0, "falha", "outro", [("C1", "nao_atende"), ("C2", "atende")])
    judge(db, "r002", 0, "sucesso", None, [("C1", "atende"), ("C2", "na")])
    judge(db, "r001", 1, "sucesso", None, [("C1", "atende"), ("C2", "atende")])
    judge(db, "tune", 0, "sucesso")

    out = tmp_path / "export"
    report = export_main(db, out, casos)

    execucoes = read_csv(out / "execucoes.csv")
    assert execucoes[0] == [
        "caso",
        "grupo",
        "modelo",
        "versao",
        "repeticao",
        "resultado",
        "tipo_falha",
        "tempo_s",
        "tokens",
        "custo_usd",
    ]
    total_final = rows(db, "SELECT COUNT(*) FROM runs WHERE conjunto='final'")[0][0]
    assert len(execucoes) == total_final + 1
    by_rep = {(r[2], r[3], r[4]): r for r in execucoes[1:] if r[0] == "F-PAG-02"}
    first = dict(zip(execucoes[0], by_rep[(MODELOS[0], "completo", "1")], strict=True))
    assert first["resultado"] == "falha" and first["tipo_falha"] == "outro"
    assert first["tempo_s"] == "4.500" and first["tokens"] == "1200" and first["custo_usd"] == "0.004"
    assert report["sem_julgamento_juiz"] == total_final - 2

    criterios = read_csv(out / "criterios.csv")
    assert criterios[0] == [
        "run_id",
        "caso",
        "grupo",
        "modelo",
        "versao",
        "repeticao",
        "criterio_id",
        "regra_protegida",
        "resultado",
    ]
    r001 = {r[6]: r for r in criterios[1:] if r[0] == "r001"}
    assert r001["C1"][7] == "Pagamento só com aprovado" and r001["C1"][8] == "nao_atende"
    assert r001["C2"][7] == "" and r001["C2"][8] == "atende"
    assert all(r[1] == "F-PAG-02" for r in criterios[1:])
    assert (
        len(criterios)
        == 1 + 2 * rows(db, "SELECT COUNT(*) FROM runs WHERE conjunto='final' AND caso_id='F-PAG-02'")[0][0]
    )
    assert not any(r[0] == "tune" for r in criterios[1:])


def test_export_agreement_files_cover_sample_with_blanks(db, casos, tmp_path):
    first, second = draw(db, n=8, n2=4, semente=3)
    alvo = second[0]
    judge(db, alvo, 0, "falha", "outro", [("C1", "nao_atende"), ("C2", "atende")])
    judge(db, alvo, 1, "sucesso", None, [("C1", "atende"), ("C2", "atende")])
    judge(db, alvo, 2, "falha", "outro", [("C1", "nao_atende")])

    out = tmp_path / "export"
    report = export_main(db, out, casos)

    geral = read_csv(out / "concordancia-geral.csv")
    assert geral[0] == ["run_id", "caso", "modelo", "versao", "juiz", "avaliador1", "avaliador2"]
    assert {r[0] for r in geral[1:]} == set(first)
    linha = next(r for r in geral[1:] if r[0] == alvo)
    assert linha[4:] == ["falha", "sucesso", "falha"]
    outra = next(r for r in geral[1:] if r[0] != alvo)
    assert outra[4:] == ["", "", ""]

    crit = read_csv(out / "concordancia-criterios.csv")
    assert crit[0] == ["run_id", "caso", "modelo", "versao", "criterio_id", "juiz", "avaliador1", "avaliador2"]
    alvo_rows = {r[4]: r[5:] for r in crit[1:] if r[0] == alvo}
    assert alvo_rows == {"C1": ["nao_atende", "atende", "nao_atende"], "C2": ["atende", "atende", ""]}
    assert report["amostra"] == 8
    assert report["amostra_sem_avaliador1"] == 7
    assert report["amostra_sem_avaliador2"] == 3
