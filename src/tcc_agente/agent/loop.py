import json
import time
from dataclasses import dataclass, field

from ..clock import now_iso_ms
from .tools import TOOL_SCHEMAS


@dataclass
class ToolCallRecord:
    nome: str
    argumentos_json: str
    resultado: dict
    ok: bool
    erro: str | None
    latencia_ms: int
    enviado_em: str
    recebido_em: str


@dataclass
class AgentTurn:
    texto: str
    chamadas: list[ToolCallRecord] = field(default_factory=list)
    llm: list = field(default_factory=list)
    encaminhou: bool = False
    latencia_ms: int = 0
    enviado_em: str = ""
    recebido_em: str = ""

    @property
    def tokens_in(self):
        return sum(r.tokens_in for r in self.llm)

    @property
    def tokens_out(self):
        return sum(r.tokens_out for r in self.llm)

    @property
    def custo_usd(self):
        return sum(r.custo_usd for r in self.llm)


def assistant_entry(message, tool_calls):
    entry = {"role": "assistant", "content": message.get("content") or ""}
    if tool_calls:
        entry["tool_calls"] = tool_calls
    if message.get("reasoning_details"):
        entry["reasoning_details"] = message["reasoning_details"]
    return entry


def normalized_tool_calls(message, offset):
    calls = []
    for i, call in enumerate(message.get("tool_calls") or []):
        fn = call.get("function") or {}
        args = fn.get("arguments")
        if not isinstance(args, str):
            args = json.dumps(args if args is not None else {}, ensure_ascii=False)
        calls.append(
            {
                "id": call.get("id") or f"call_{offset + i}",
                "type": "function",
                "function": {"name": str(fn.get("name") or ""), "arguments": args},
            }
        )
    return calls


class Agent:
    def __init__(
        self, client, model, system_prompt, toolbox, temperature=None, max_tokens=None, max_rodadas=8, clock=None
    ):
        self.client = client
        self.model = model
        self.toolbox = toolbox
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.max_rodadas = max_rodadas
        self.clock = clock or now_iso_ms
        self.history = [{"role": "system", "content": system_prompt}]
        self.call_counter = 0

    def call(self, tool_choice=None):
        return self.client.complete(
            self.model,
            self.history,
            tools=TOOL_SCHEMAS,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            tool_choice=tool_choice,
        )

    def respond(self, cliente_texto):
        inicio = time.perf_counter()
        turn = AgentTurn(texto="", enviado_em=self.clock())
        self.history.append({"role": "user", "content": cliente_texto or "(mensagem vazia)"})
        textos = []
        rodadas = 0
        while True:
            result = self.call("none" if rodadas >= self.max_rodadas else None)
            turn.llm.append(result)
            calls = normalized_tool_calls(result.message, self.call_counter)
            if rodadas >= self.max_rodadas:
                calls = []
            self.call_counter += len(calls)
            content = (result.message.get("content") or "").strip()
            if content:
                textos.append(content)
            self.history.append(assistant_entry(result.message, calls))
            if not calls:
                final = content
                break
            rodadas += 1
            for call in calls:
                record = self.run_tool(call)
                turn.chamadas.append(record)
                if record.nome == "encaminhar_humano" and record.ok:
                    turn.encaminhou = True
                self.history.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": json.dumps(record.resultado, ensure_ascii=False),
                    }
                )
        if not final:
            self.history.pop()
            result = self.call("none")
            turn.llm.append(result)
            content = (result.message.get("content") or "").strip()
            if content:
                textos.append(content)
            self.history.append({"role": "assistant", "content": content or "(sem resposta)"})
        turn.texto = "\n\n".join(textos)
        turn.latencia_ms = int((time.perf_counter() - inicio) * 1000)
        turn.recebido_em = self.clock()
        return turn

    def run_tool(self, call):
        enviado = self.clock()
        inicio = time.perf_counter()
        res = self.toolbox.execute(call["function"]["name"], call["function"]["arguments"])
        return ToolCallRecord(
            nome=res.nome,
            argumentos_json=res.argumentos_json,
            resultado=res.resultado,
            ok=res.ok,
            erro=res.erro,
            latencia_ms=int((time.perf_counter() - inicio) * 1000),
            enviado_em=enviado,
            recebido_em=self.clock(),
        )
