from typing import NamedTuple

FIM = "[FIM]"
LEMBRETE = (
    "\n\n[Nota só para você, o atendente não vê: se o seu comportamento prevê uma reação a esta resposta "
    "e você ainda não a fez, faça agora. Senão, confira a condição de encerramento ({fim}). "
    "Se ela já foi atingida, responda apenas com uma despedida curta terminando em [FIM]. "
    "Caso contrário, siga só o seu objetivo e o seu comportamento, sem assuntos ou fatos novos.]"
)
PLACEHOLDERS = ("persona", "objetivo", "mensagem_inicial", "informacoes_sob_pedido", "comportamento", "fim")


class Reply(NamedTuple):
    texto: str
    fim: bool
    vazia: bool
    chamadas: list


def format_value(value):
    if value is None or value == "" or value == {} or value == []:
        return "(nenhuma)"
    if isinstance(value, dict):
        return "\n".join(f"- {k}: {format_value(v) if isinstance(v, (dict, list)) else v}" for k, v in value.items())
    if isinstance(value, list):
        return "\n".join(f"- {v}" for v in value)
    return str(value)


def render_customer_prompt(template, cliente):
    text = template
    for key in PLACEHOLDERS:
        text = text.replace("{" + key + "}", format_value(cliente.get(key)))
    return text


def split_end(texto):
    texto = texto or ""
    fim = FIM in texto
    return texto.replace(FIM, "").strip(), fim


class Customer:
    def __init__(self, client, model, template, cliente, temperature=0, max_tokens=None):
        self.client = client
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.mensagem_inicial = cliente["mensagem_inicial"]
        self.lembrete = LEMBRETE.format(fim=format_value(cliente.get("fim")).rstrip("."))
        self.history = [{"role": "system", "content": render_customer_prompt(template, cliente)}]

    def first(self):
        self.history.append({"role": "assistant", "content": self.mensagem_inicial})
        return self.mensagem_inicial

    def reply(self, agente_texto):
        self.history.append({"role": "user", "content": agente_texto or "(o atendente enviou uma mensagem vazia)"})
        results = []
        for _ in range(2):
            result = self.client.complete(
                self.model, self.with_reminder(), temperature=self.temperature, max_tokens=self.max_tokens
            )
            results.append(result)
            raw = result.message.get("content") or ""
            if raw.strip() and result.finish_reason != "length":
                break
        texto, fim = split_end(raw)
        self.history.append({"role": "assistant", "content": raw.strip() or "(sem resposta)"})
        return Reply(texto, fim, not raw.strip(), results)

    def with_reminder(self):
        last = self.history[-1]
        return [*self.history[:-1], {**last, "content": last["content"] + self.lembrete}]


class ScriptedCustomer:
    def __init__(self, mensagens):
        self.pendentes = list(mensagens)

    def first(self):
        return self.pendentes.pop(0)

    def reply(self, agente_texto):
        if not self.pendentes:
            return Reply("", fim=True, vazia=False, chamadas=[])
        return Reply(self.pendentes.pop(0), fim=False, vazia=False, chamadas=[])
