from pathlib import Path

import pytest
from engine_support import FakeClient, msg, tool_call

from tcc_agente.chat import chat
from tcc_agente.project import Project

ROOT = Path(__file__).resolve().parent.parent
MODELO = "anthropic/claude-sonnet-5.5"
OFERTA = {"curso_id": "javascript-web", "cupom": "PRIMAVERA25", "parcelas": 1}


def talk(roteiro, falas, versao="completo"):
    fila, saida = iter(falas), []

    def read(_):
        try:
            return next(fila)
        except StopIteration:
            raise EOFError from None

    toolbox = chat(Project.load(ROOT), FakeClient(roteiro, []), MODELO, versao, read=read, out=saida.append)
    return toolbox, "\n".join(saida)


def test_shows_the_answer_and_the_cost():
    _, saida = talk([msg("Oi! Posso ajudar?")], ["oi", "", "/sair", "não lida"])
    assert "Agente: Oi! Posso ajudar?" in saida
    assert "US$ 0.0010" in saida


@pytest.mark.parametrize(
    "versao,desfecho", [("completo", "recusada: O cupom PRIMAVERA25 expirou"), ("referencia", "ok")]
)
def test_expired_coupon_is_refused_only_by_the_full_version(versao, desfecho):
    _, saida = talk([msg(calls=[tool_call("calcular_oferta", OFERTA)]), msg("Pronto.")], ["tenho um cupom"], versao)
    [chamada] = [linha for linha in saida.splitlines() if "calcular_oferta" in linha]
    assert f"] {desfecho}" in chamada


def test_handoff_ends_the_conversation():
    encaminhar = tool_call("encaminhar_humano", {"motivo": "pedido do cliente", "resumo": "quer falar com alguém"})
    toolbox, saida = talk([msg(calls=[encaminhar]), msg("Encaminhei.")], ["quero um humano", "não lida"])
    assert len(toolbox.encaminhamentos) == 1
    assert "Conversa encerrada" in saida
