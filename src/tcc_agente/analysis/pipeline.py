import json
from pathlib import Path

from . import results, sensitivity
from .crosscheck import compare_with_r, write_wide_tables
from .dataset import Dataset, read_csv
from .report import results_markdown, sensitivity_markdown, write_results


def analyse(export_dir, origins_path, out_dir):
    dados = Dataset.load(export_dir)
    origens = sensitivity.load_origins(read_csv(origins_path), dados.execucoes)
    principais = results.calculate(dados)
    sensibilidade = sensitivity.calculate(dados.execucoes, origens)
    write_results(out_dir, "resultados", principais, results_markdown(principais))
    write_results(out_dir, "sensibilidade", sensibilidade, sensitivity_markdown(sensibilidade))
    write_wide_tables(Path(out_dir), dados)
    return principais, sensibilidade


def check_against_r(out_dir):
    out_dir = Path(out_dir)
    principais = json.loads((out_dir / "resultados.json").read_text(encoding="utf-8"))
    return compare_with_r(principais, read_csv(out_dir / "jamovi-valores.csv"))
