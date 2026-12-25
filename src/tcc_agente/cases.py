import json
from pathlib import Path

CASE_DIRS = {"ajuste": "ajuste", "final": "finais", "seguranca": "seguranca"}


def case_path(casos_dir, conjunto, caso_id):
    return Path(casos_dir) / CASE_DIRS[conjunto] / f"{caso_id}.json"


def case_files(casos_dir, conjunto):
    return sorted((Path(casos_dir) / CASE_DIRS[conjunto]).glob("*.json"))


def read_case(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
