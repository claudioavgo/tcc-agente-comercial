import json
from pathlib import Path

from tcc_agente.evaluation.judge import JudgeConfig, check_frozen
from tcc_agente.project import Project, sha256

ROOT = Path(__file__).resolve().parent.parent
ALTERADO_DEPOIS_DO_CONGELAMENTO = {"config.toml"}


def frozen(nome):
    return json.loads((ROOT / "data" / nome).read_text(encoding="utf-8"))


def changed_files(congelamento):
    return {f for f, h in congelamento["arquivos"].items() if sha256((ROOT / f).read_bytes()) != h}


def test_main_study_inputs_are_the_frozen_ones():
    congelamento = frozen("congelamento.json")
    assert len(congelamento["config_hash_por_caso"]) == 30
    assert changed_files(congelamento) == ALTERADO_DEPOIS_DO_CONGELAMENTO


def test_security_inputs_are_the_frozen_ones():
    congelamento = frozen("congelamento-seguranca.json")
    project = Project.load(ROOT)
    assert changed_files(congelamento) == set()
    assert congelamento["config_hash_por_caso"] == {
        caso["id"]: project.config_hash(f) for caso, f in project.load_cases("seguranca")
    }


def test_judge_is_the_frozen_one():
    project = Project.load(ROOT)
    check_frozen(ROOT / project.config["juiz"]["congelamento"], JudgeConfig.from_project(project))


def test_only_the_judge_section_was_added_to_the_config():
    antes_do_juiz, _ = (ROOT / "config.toml").read_bytes().split(b"\n[juiz]\n")
    assert sha256(antes_do_juiz) == frozen("congelamento.json")["arquivos"]["config.toml"]
