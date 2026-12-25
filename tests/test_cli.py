import shutil
from pathlib import Path

import pytest

from tcc_agente import chat, cli
from tcc_agente.evaluation import db

ROOT = Path(__file__).resolve().parent.parent


def tcc(*args, raiz=ROOT):
    with pytest.raises(SystemExit) as saida:
        cli.main(["--raiz", str(raiz), *map(str, args)])
    return saida.value.code


@pytest.fixture
def copia(tmp_path):
    raiz = tmp_path / "estudo"
    shutil.copytree(ROOT / "data", raiz / "data", ignore=shutil.ignore_patterns("*.db*"))
    for pasta in ("casos", "prompts"):
        shutil.copytree(ROOT / pasta, raiz / pasta)
    shutil.copy(ROOT / "config.toml", raiz)
    return raiz


@pytest.mark.parametrize("comando", ["checar", "sortear", "julgar", "exportar", "seguranca"])
def test_a_missing_database_is_reported_and_not_created(comando, tmp_path, monkeypatch):
    monkeypatch.setattr("tcc_agente.rating.app.serve", lambda *_: pytest.fail("abriu a interface"))
    banco = tmp_path / "falta.db"
    assert "falta.db não existe" in tcc(comando, "--db", banco)
    assert not banco.exists()


def test_a_known_error_is_shown_in_one_line(tmp_path):
    vazio = tmp_path / "vazio.db"
    db.connect(vazio).close()
    assert tcc("sortear", "--db", vazio) == "amostra de 30 maior que as 0 execuções elegíveis"
    assert "execucoes.csv" in tcc("analisar", "--dados", tmp_path, "--saida", tmp_path / "saida")


@pytest.mark.parametrize(
    "comando,arquivo", [("freeze", "congelamento.json"), ("congelar-juiz", "congelamento-juiz.json")]
)
def test_a_freeze_is_only_replaced_on_request(comando, arquivo, copia):
    congelamento = copia / "data" / arquivo
    original = congelamento.read_bytes()
    assert "use --forcar" in tcc(comando, raiz=copia)
    assert congelamento.read_bytes() == original
    assert tcc(comando, "--forcar", raiz=copia) == 0
    assert congelamento.read_bytes() != original


@pytest.mark.parametrize(
    "pedido,usado",
    [
        ("claude", "anthropic/claude-sonnet-5.5"),
        ("gpt", "openai/gpt-6.1-sol"),
        ("anthropic/claude-sonnet-5", "anthropic/claude-sonnet-5"),
    ],
)
def test_short_names_choose_a_study_model_and_full_names_are_kept(pedido, usado, monkeypatch):
    escolhidos = []
    monkeypatch.setenv("OPENROUTER_API_KEY", "chave")
    monkeypatch.setattr(chat, "chat", lambda project, client, modelo, versao: escolhidos.append(modelo))
    assert tcc("conversar", "--modelo", pedido) == 0
    assert escolhidos == [usado]
