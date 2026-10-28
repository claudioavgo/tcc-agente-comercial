import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 520, 522, 524, 529}


class TransportError(RuntimeError):
    pass


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class LLMResult:
    message: dict
    modelo: str
    latencia_ms: int
    tokens_in: int
    tokens_out: int
    custo_usd: float
    finish_reason: str | None
    generation_id: str | None
    enviado_em: str
    recebido_em: str


def cache_block(message):
    content = message.get("content")
    if not isinstance(content, str) or not content:
        return message
    return {**message, "content": [{"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}]}


def with_cache_breakpoints(messages):
    marked = list(messages)
    alvos = [i for i, m in enumerate(marked) if m["role"] == "system"][:1]
    users = [i for i, m in enumerate(marked) if m["role"] == "user"]
    alvos += users[-1:]
    for i in alvos:
        marked[i] = cache_block(marked[i])
    return marked


class OpenRouterClient:
    def __init__(self, api_key, url, timeout_s=180, tentativas_extras=3, sleep=time.sleep, cache_anthropic=True):
        self.url = url
        self.cache_anthropic = cache_anthropic
        self.tentativas_extras = tentativas_extras
        self.sleep = sleep
        self.http = httpx.Client(
            timeout=timeout_s,
            headers={
                "Authorization": f"Bearer {api_key}",
                "HTTP-Referer": "https://escolaatlas.example",
                "X-Title": "TCC agente comercial",
            },
        )

    def complete(self, model, messages, tools=None, temperature=None, max_tokens=None, tool_choice=None, extra=None):
        if self.cache_anthropic and model.startswith("anthropic/"):
            messages = with_cache_breakpoints(messages)
        body = {"model": model, "messages": messages, "usage": {"include": True}}
        if tools:
            body["tools"] = tools
        if tool_choice:
            body["tool_choice"] = tool_choice
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens:
            body["max_tokens"] = max_tokens
        if extra:
            body.update(extra)
        ultimo = None
        for tentativa in range(self.tentativas_extras + 1):
            if tentativa:
                self.sleep(min(2 ** tentativa, 20))
            enviado = now_iso()
            inicio = time.perf_counter()
            try:
                resp = self.http.post(self.url, json=body)
            except httpx.HTTPError as exc:
                ultimo = f"{type(exc).__name__}: {exc}"
                continue
            latencia = int((time.perf_counter() - inicio) * 1000)
            if resp.status_code in RETRY_STATUS:
                ultimo = f"HTTP {resp.status_code}: {resp.text[:300]}"
                continue
            if resp.status_code >= 400:
                raise TransportError(f"HTTP {resp.status_code}: {resp.text[:500]}")
            try:
                data = resp.json()
            except ValueError:
                ultimo = f"resposta não JSON: {resp.text[:300]}"
                continue
            if data.get("error") or not data.get("choices"):
                ultimo = f"erro do provedor: {str(data.get('error') or data)[:300]}"
                continue
            choice = data["choices"][0]
            if choice.get("error"):
                ultimo = f"erro na escolha: {str(choice['error'])[:300]}"
                continue
            usage = data.get("usage") or {}
            return LLMResult(
                message=choice.get("message") or {},
                modelo=data.get("model", model),
                latencia_ms=latencia,
                tokens_in=int(usage.get("prompt_tokens") or 0),
                tokens_out=int(usage.get("completion_tokens") or 0),
                custo_usd=float(usage.get("cost") or 0.0),
                finish_reason=choice.get("finish_reason"),
                generation_id=data.get("id"),
                enviado_em=enviado,
                recebido_em=now_iso(),
            )
        raise TransportError(f"falha após {self.tentativas_extras + 1} tentativas: {ultimo}")
