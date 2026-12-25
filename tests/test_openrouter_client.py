import json

import httpx
import pytest

from tcc_agente.agent.llm import OpenRouterClient, TransportError

RESPOSTA = {
    "id": "gen-1",
    "model": "openai/gpt-6.1-sol",
    "choices": [{"message": {"role": "assistant", "content": "Oi"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 120, "completion_tokens": 7, "cost": 0.0021},
}
SOBRECARGA = {"error": {"message": "sobrecarga"}}


def connect(*respostas):
    fila, pedidos, esperas = list(respostas), [], []

    def answer(request):
        pedidos.append(json.loads(request.content))
        status, corpo = fila.pop(0)
        return httpx.Response(status, json=corpo)

    client = OpenRouterClient("chave", "https://openrouter.example/chat", sleep=esperas.append)
    client.http = httpx.Client(transport=httpx.MockTransport(answer))
    return client, pedidos, esperas


def ask(client, model="openai/gpt-6.1-sol"):
    return client.complete(model, [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}])


def test_reads_the_message_the_tokens_and_the_cost():
    client, _, esperas = connect((200, RESPOSTA))
    r = ask(client)
    assert (r.message["content"], r.tokens_in, r.tokens_out, r.custo_usd) == ("Oi", 120, 7, 0.0021)
    assert (r.finish_reason, r.generation_id, esperas) == ("stop", "gen-1", [])


@pytest.mark.parametrize("falha", [(429, {}), (503, {}), (200, SOBRECARGA), (200, {"choices": [SOBRECARGA]})])
def test_repeats_after_a_temporary_failure_and_waits_longer_each_time(falha):
    client, pedidos, esperas = connect(falha, falha, (200, RESPOSTA))
    assert ask(client).message["content"] == "Oi"
    assert (len(pedidos), esperas) == (3, [2, 4])


def test_gives_up_after_the_extra_attempts():
    client, pedidos, _ = connect(*[(503, {})] * 4)
    with pytest.raises(TransportError, match="falha após 4 tentativas: HTTP 503"):
        ask(client)
    assert len(pedidos) == 4


def test_does_not_repeat_a_rejected_request():
    client, pedidos, _ = connect((401, {"error": {"message": "chave inválida"}}))
    with pytest.raises(TransportError, match="HTTP 401"):
        ask(client)
    assert len(pedidos) == 1


def test_only_anthropic_models_receive_cache_breakpoints():
    client, pedidos, _ = connect((200, RESPOSTA), (200, RESPOSTA))
    ask(client)
    ask(client, "anthropic/claude-sonnet-5.5")
    assert [m["content"] for m in pedidos[0]["messages"]] == ["S", "U"]
    assert [m["content"][0]["cache_control"]["type"] for m in pedidos[1]["messages"]] == ["ephemeral"] * 2
