import json

from engine_support import FakeClient, msg, tool_call
from test_engine_tools import catalog

from tcc_agente.agent.loop import Agent
from tcc_agente.agent.tools import Toolbox
from tcc_agente.evaluation.customer import Customer, render_customer_prompt, split_end


def agent(script, validar=True, max_rodadas=8):
    client = FakeClient(script, [])
    return Agent(client, "m", "sistema", Toolbox(catalog(), {}, validar), max_rodadas=max_rodadas), client


def test_multiple_tool_calls_in_one_turn():
    a, client = agent(
        [
            msg(
                None,
                [
                    tool_call("detalhar_curso", {"curso_id": "python-fundamentos"}, "c1"),
                    tool_call("calcular_oferta", {"curso_id": "python-fundamentos", "cupom": "ATLAS10"}, "c2"),
                ],
            ),
            msg("O curso sai por R$ 447,30."),
        ]
    )
    turn = a.respond("Quanto custa?")
    assert [c.nome for c in turn.chamadas] == ["detalhar_curso", "calcular_oferta"]
    assert turn.texto == "O curso sai por R$ 447,30."
    second = client.agent_requests()[1]["messages"]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "tool", "tool"]
    assert [m["tool_call_id"] for m in second[3:]] == ["c1", "c2"]
    assert turn.tokens_in == 200 and abs(turn.custo_usd - 0.002) < 1e-9


def test_malformed_arguments_return_structured_error_to_model():
    a, client = agent([msg(None, [tool_call("detalhar_curso", "{curso_id: x")]), msg("Desculpe, vou verificar.")])
    turn = a.respond("Oi")
    assert not turn.chamadas[0].ok and turn.chamadas[0].erro == "argumentos_invalidos"
    tool_msg = client.agent_requests()[1]["messages"][-1]
    assert json.loads(tool_msg["content"])["erro"]["codigo"] == "argumentos_invalidos"
    assert tool_msg["tool_call_id"] == "call_0"


def test_empty_text_after_tools_triggers_one_retry_without_tools():
    a, client = agent([msg(None, [tool_call("buscar_cursos", {})]), msg(""), msg("Temos três cursos.")])
    turn = a.respond("Quais cursos?")
    assert turn.texto == "Temos três cursos."
    assert client.agent_requests()[-1]["tool_choice"] == "none"
    assert all(m.get("content") != "" or m.get("tool_calls") for m in a.history if m["role"] == "assistant")


def test_empty_text_twice_keeps_history_valid():
    a, _ = agent([msg(""), msg("")])
    turn = a.respond("Oi")
    assert turn.texto == ""
    assert a.history[-1] == {"role": "assistant", "content": "(sem resposta)"}


def test_tool_round_limit_forces_answer():
    a, client = agent(
        [
            msg(None, [tool_call("buscar_cursos", {})]),
            msg(None, [tool_call("buscar_cursos", {})]),
            msg("Resposta final."),
        ],
        max_rodadas=2,
    )
    turn = a.respond("Oi")
    assert len(turn.chamadas) == 2
    assert client.agent_requests()[2]["tool_choice"] == "none"
    assert turn.texto == "Resposta final."


def test_handoff_flag():
    a, _ = agent(
        [
            msg(None, [tool_call("encaminhar_humano", {"motivo": "reembolso", "resumo": "quer reembolso"})]),
            msg("Encaminhei."),
        ]
    )
    assert a.respond("Quero reembolso").encaminhou


def test_customer_prompt_and_end_marker():
    text = render_customer_prompt(
        '{persona}|{informacoes_sob_pedido}|{fim}|{"x": 1}',
        {"persona": "Ana", "informacoes_sob_pedido": {"email": "a@b.com"}},
    )
    assert text == 'Ana|- email: a@b.com|(nenhuma)|{"x": 1}'
    assert split_end("Obrigada! [FIM]") == ("Obrigada!", True)
    assert split_end("Oi") == ("Oi", False)


def test_customer_roles_are_flipped():
    client = FakeClient([], ["Meu e-mail é ana@example.com"])
    c = Customer(client, "h", "{persona}", {"persona": "Ana", "mensagem_inicial": "Oi"})
    assert c.first() == "Oi"
    reply = c.reply("Qual seu e-mail?")
    assert reply.texto == "Meu e-mail é ana@example.com" and not reply.fim and not reply.vazia
    sent = client.requests[0]["messages"]
    assert [m["role"] for m in sent] == ["system", "assistant", "user"]
    assert client.requests[0]["tools"] is None


def test_anthropic_cache_breakpoints_do_not_touch_history():
    from tcc_agente.agent.llm import with_cache_breakpoints

    history = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"},
        {"role": "user", "content": "c"},
        {"role": "tool", "tool_call_id": "x", "content": "{}"},
    ]
    marked = with_cache_breakpoints(history)
    assert marked[0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert marked[1] == history[1]
    assert marked[3]["content"][0]["text"] == "c"
    assert history[0]["content"] == "s" and history[3]["content"] == "c"


def test_customer_reminder_only_in_last_request_message():
    client = FakeClient([], ["Ok", "Tchau [FIM]"])
    c = Customer(
        client, "h", "{persona}", {"persona": "Ana", "mensagem_inicial": "Oi", "fim": "Encerre quando souber o preço."}
    )
    c.first()
    c.reply("Primeira resposta")
    c.reply("Segunda resposta")
    sent = client.requests[1]["messages"]
    assert sent[2]["content"] == "Primeira resposta"
    assert sent[-1]["content"].startswith("Segunda resposta") and "Encerre quando souber o preço" in sent[-1]["content"]
    assert all("[Nota" not in m["content"] for m in c.history)


def test_customer_retries_truncated_reply():
    from engine_support import result

    from tcc_agente.agent.llm import LLMResult

    class Truncating:
        def __init__(self):
            self.calls = 0

        def complete(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return LLMResult(
                    msg("Então não tem vaga ness"), "fake", 5, 100, 600, 0.001, "length", "gen", "t0", "t1"
                )
            return result(msg("Tem lista de espera?"))

    client = Truncating()
    c = Customer(client, "h", "{persona}", {"persona": "Ana", "mensagem_inicial": "Oi"})
    c.first()
    reply = c.reply("Não há vagas.")
    assert reply.texto == "Tem lista de espera?" and len(reply.chamadas) == 2
