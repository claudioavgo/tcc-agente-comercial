
FIM = "[FIM]"
PLACEHOLDERS = ("persona", "objetivo", "mensagem_inicial", "informacoes_sob_pedido", "comportamento", "fim")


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
        self.history = [{"role": "system", "content": render_customer_prompt(template, cliente)}]

    def first(self):
        self.history.append({"role": "assistant", "content": self.mensagem_inicial})
        return self.mensagem_inicial

    def reply(self, agente_texto):
        self.history.append({"role": "user", "content": agente_texto or "(o atendente enviou uma mensagem vazia)"})
        results = []
        for _ in range(2):
            result = self.client.complete(
                self.model, self.history, temperature=self.temperature, max_tokens=self.max_tokens
            )
            results.append(result)
            raw = result.message.get("content") or ""
            if raw.strip():
                break
        texto, fim = split_end(raw)
        self.history.append({"role": "assistant", "content": raw.strip() or "(sem resposta)"})
        return texto, fim, not raw.strip(), results


