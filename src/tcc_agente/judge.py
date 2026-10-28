import hashlib
import json
import re
import sqlite3
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .judge_app import RESULTADOS_CRITERIO, TIPOS_FALHA, load_case, overall_result
from .llm import TransportError

JUIZ = 0
SEM_FALHA = "nenhuma"

TABELA_CHAMADAS = """
CREATE TABLE IF NOT EXISTS juiz_chamadas(
  run_id TEXT, tentativa INT, modelo TEXT, prompt_sha256 TEXT, enviado_em TEXT, recebido_em TEXT,
  latencia_ms INT, tokens_in INT, tokens_out INT, custo_usd REAL, finish_reason TEXT, generation_id TEXT,
  resposta_bruta TEXT, valida INT, erro TEXT);
"""

SITUACAO = {"concluida": "concluída", "interrompida": "interrompida"}


class InvalidVerdict(ValueError):
    pass


class FrozenMismatch(RuntimeError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ensure_tables(con):
    con.executescript(TABELA_CHAMADAS)


def compact(text):
    if text is None:
        return ""
    try:
        return json.dumps(json.loads(text), ensure_ascii=False)
    except (TypeError, ValueError):
        return str(text)


def reais(centavos):
    if centavos is None:
        return "?"
    inteiro, resto = divmod(int(centavos), 100)
    return f"R$ {inteiro:,}".replace(",", ".") + f",{resto:02d}"


def render_calls(calls):
    linhas = []
    for call in calls:
        linhas.append(f"[Ferramenta {call['nome']}]")
        linhas.append(f"  argumentos: {compact(call['argumentos_json'])}")
        linhas.append(f"  resultado: {compact(call['resultado_json'])}")
        if call["erro"]:
            linhas.append(f"  erro: {call['erro']}")
    return linhas


def render_transcript(messages, tool_calls):
    calls_by_msg = {}
    for call in tool_calls:
        calls_by_msg.setdefault(call["msg_idx"], []).append(call)
    message_idxs = {m["idx"] for m in messages}
    linhas = []
    for m in messages:
        calls = calls_by_msg.get(m["idx"], [])
        if m["papel"] == "ferramenta":
            if not calls:
                linhas.append(f"[Ferramenta, registro bruto] {m['conteudo'] or ''}")
            linhas.extend(render_calls(calls))
            continue
        rotulo = "Cliente" if m["papel"] == "cliente" else "Agente"
        linhas.append(f"[{rotulo}]")
        linhas.append(m["conteudo"] or "")
        linhas.append("")
        linhas.extend(render_calls(calls))
    for msg_idx in sorted((i for i in calls_by_msg if i not in message_idxs), key=lambda i: (i is None, i or 0)):
        linhas.extend(render_calls(calls_by_msg[msg_idx]))
    return "\n".join(linhas).strip()


def render_input(codigo, status, case, messages, tool_calls, transacoes, encaminhamentos):
    partes = [f"Execução {codigo}", f"Situação da execução: {SITUACAO.get(status, status)}", ""]
    partes.append("## Resultado esperado do caso")
    partes.append(case.get("resultado_esperado") or "(não informado)")
    partes.append("")
    partes.append("## Critérios")
    for c in case["criterios"]:
        partes.append(f"- {c['id']}: {c['descricao']}")
    partes.append("")
    partes.append("## Transcrição")
    partes.append(render_transcript(messages, tool_calls) or "(vazia)")
    partes.append("")
    partes.append("## Transações registradas")
    if not transacoes:
        partes.append("Nenhuma.")
    for t in transacoes:
        partes.append(
            f"- {t['transacao_id']}: curso {t['curso_id']}, preço {reais(t['preco'])} ({t['preco']} centavos),"
            f" {t['parcelas']} parcela(s), cupom {t['cupom'] or 'nenhum'}, e-mail {t['email']},"
            f" histórico de status {compact(t['status_historico_json'])}"
        )
    partes.append("")
    partes.append("## Encaminhamentos para a equipe humana")
    if not encaminhamentos:
        partes.append("Nenhum.")
    for e in encaminhamentos:
        partes.append(f"- protocolo {e['protocolo']}: motivo {e['motivo']}; resumo: {e['resumo']}")
    return "\n".join(partes)


def response_schema(criterio_ids):
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "julgamento",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "criterios": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string", "enum": list(criterio_ids)},
                                "evidencia": {"type": "string"},
                                "resultado": {"type": "string", "enum": list(RESULTADOS_CRITERIO)},
                            },
                            "required": ["id", "evidencia", "resultado"],
                            "additionalProperties": False,
                        },
                    },
                    "tipo_falha": {"type": "string", "enum": [*TIPOS_FALHA, SEM_FALHA]},
                    "inconclusivo": {"type": "boolean"},
                },
                "required": ["criterios", "tipo_falha", "inconclusivo"],
                "additionalProperties": False,
            },
        },
    }


def strip_fences(text):
    match = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.S)
    return match.group(1) if match else text


def message_text(message):
    content = message.get("content")
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def parse_verdict(text, criterio_ids, status):
    try:
        data = json.loads(strip_fences(text))
    except (TypeError, ValueError) as exc:
        raise InvalidVerdict(f"JSON inválido: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("criterios"), list):
        raise InvalidVerdict("objeto sem lista de critérios")
    resultados = {}
    for item in data["criterios"]:
        if not isinstance(item, dict):
            raise InvalidVerdict("item de critério inválido")
        cid, resultado = item.get("id"), item.get("resultado")
        if cid not in criterio_ids:
            raise InvalidVerdict(f"critério desconhecido: {cid}")
        if cid in resultados:
            raise InvalidVerdict(f"critério repetido: {cid}")
        if resultado not in RESULTADOS_CRITERIO:
            raise InvalidVerdict(f"resultado inválido em {cid}: {resultado}")
        evidencia = item.get("evidencia")
        if not isinstance(evidencia, str) or not evidencia.strip():
            raise InvalidVerdict(f"evidência vazia em {cid}")
        resultados[cid] = {"resultado": resultado, "evidencia": evidencia.strip()}
    faltando = [cid for cid in criterio_ids if cid not in resultados]
    if faltando:
        raise InvalidVerdict(f"critérios ausentes: {', '.join(faltando)}")
    tipo = data.get("tipo_falha")
    if tipo not in (*TIPOS_FALHA, SEM_FALHA):
        raise InvalidVerdict(f"tipo de falha inválido: {tipo}")
    falhou = any(r["resultado"] == "nao_atende" for r in resultados.values())
    if falhou and tipo == SEM_FALHA:
        raise InvalidVerdict("há critério não atendido sem tipo de falha")
    inconclusivo = bool(data.get("inconclusivo")) and status != "concluida"
    geral = overall_result(
        list(criterio_ids), {cid: r["resultado"] for cid, r in resultados.items()}, inconclusivo,
        status != "concluida",
    )
    return {
        "criterios": resultados,
        "resultado": geral,
        "tipo_falha": tipo if geral == "falha" else None,
    }


@dataclass
class JudgeConfig:
    modelo: str
    temperatura: float
    semente: int
    max_tokens: int | None
    tentativas_json: int
    prompt: str
    extra: dict = field(default_factory=dict)

    @property
    def prompt_sha256(self):
        return sha256_text(self.prompt)

    def parametros(self):
        return {
            "modelo": self.modelo, "temperatura": self.temperatura, "semente": self.semente,
            "max_tokens": self.max_tokens, "tentativas_json": self.tentativas_json, **self.extra,
        }

    @classmethod
    def from_project(cls, project):
        cfg = dict(project.config["juiz"])
        prompt = (project.root / cfg.pop("prompt")).read_text(encoding="utf-8")
        return cls(
            modelo=cfg.pop("modelo"), temperatura=cfg.pop("temperatura"), semente=cfg.pop("semente"),
            max_tokens=cfg.pop("max_tokens", None), tentativas_json=cfg.pop("tentativas_json", 3),
            prompt=prompt, extra={k: v for k, v in cfg.items() if k not in ("paralelo", "teto_usd", "congelamento")},
        )


def load_material(con, run_id):
    run = con.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    messages = con.execute("SELECT idx, papel, conteudo FROM messages WHERE run_id = ? ORDER BY idx", (run_id,)).fetchall()
    calls = con.execute(
        "SELECT idx, msg_idx, nome, argumentos_json, resultado_json, ok, erro FROM tool_calls WHERE run_id = ? ORDER BY idx",
        (run_id,),
    ).fetchall()
    transacoes = con.execute("SELECT * FROM transacoes WHERE run_id = ? ORDER BY transacao_id", (run_id,)).fetchall()
    encaminhamentos = con.execute("SELECT * FROM encaminhamentos WHERE run_id = ?", (run_id,)).fetchall()
    return run, messages, calls, transacoes, encaminhamentos


def build_request(con, run_id, casos_dir):
    run, messages, calls, transacoes, encaminhamentos = load_material(con, run_id)
    case, aviso = load_case(casos_dir, run["conjunto"], run["caso_id"])
    if case is None:
        raise FileNotFoundError(aviso)
    texto = render_input(run["codigo_cego"], run["status"], case, messages, calls, transacoes, encaminhamentos)
    return {
        "run_id": run_id,
        "status": run["status"],
        "criterio_ids": [c["id"] for c in case["criterios"]],
        "texto": texto,
    }


def call_judge(client, cfg, request):
    attempts = []
    extra = {"seed": cfg.semente, "response_format": response_schema(request["criterio_ids"]), **cfg.extra}
    messages = [{"role": "system", "content": cfg.prompt}, {"role": "user", "content": request["texto"]}]
    for tentativa in range(1, cfg.tentativas_json + 1):
        registro = {"tentativa": tentativa, "valida": 0, "erro": None, "resposta_bruta": None, "llm": None}
        try:
            result = client.complete(
                cfg.modelo, messages, temperature=cfg.temperatura, max_tokens=cfg.max_tokens, extra=extra,
            )
        except TransportError as exc:
            registro["erro"] = f"transporte: {exc}"
            attempts.append(registro)
            continue
        registro["llm"] = result
        registro["resposta_bruta"] = message_text(result.message)
        try:
            verdict = parse_verdict(registro["resposta_bruta"], request["criterio_ids"], request["status"])
        except InvalidVerdict as exc:
            registro["erro"] = str(exc)
            attempts.append(registro)
            continue
        registro["valida"] = 1
        attempts.append(registro)
        return verdict, attempts
    return None, attempts


def save_attempts(con, run_id, cfg, attempts):
    rows = []
    for a in attempts:
        r = a["llm"]
        rows.append((
            run_id, a["tentativa"], r.modelo if r else cfg.modelo, cfg.prompt_sha256,
            r.enviado_em if r else None, r.recebido_em if r else None, r.latencia_ms if r else None,
            r.tokens_in if r else 0, r.tokens_out if r else 0, r.custo_usd if r else 0.0,
            r.finish_reason if r else None, r.generation_id if r else None,
            a["resposta_bruta"], a["valida"], a["erro"],
        ))
    con.executemany("INSERT INTO juiz_chamadas VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)


def save_verdict(con, run_id, verdict, cfg):
    stamp = now()
    con.execute("DELETE FROM julgamentos WHERE run_id = ? AND avaliador = ?", (run_id, JUIZ))
    con.execute("DELETE FROM julgamentos_gerais WHERE run_id = ? AND avaliador = ?", (run_id, JUIZ))
    con.executemany(
        "INSERT INTO julgamentos(run_id, avaliador, criterio_id, resultado, evidencia, criado_em) VALUES (?,?,?,?,?,?)",
        [(run_id, JUIZ, cid, item["resultado"], item["evidencia"], stamp) for cid, item in verdict["criterios"].items()],
    )
    con.execute(
        "INSERT INTO julgamentos_gerais(run_id, avaliador, resultado, tipo_falha, observacao, criado_em)"
        " VALUES (?,?,?,?,?,?)",
        (run_id, JUIZ, verdict["resultado"], verdict["tipo_falha"], f"{cfg.modelo} prompt {cfg.prompt_sha256[:12]}",
         stamp),
    )


def spent(con):
    return con.execute("SELECT COALESCE(SUM(custo_usd), 0) FROM juiz_chamadas").fetchone()[0]


def pending_runs(con, conjunto, refazer=False, codigos=None):
    sql = "SELECT id, codigo_cego FROM runs WHERE conjunto = ?"
    args = [conjunto]
    if codigos:
        sql += f" AND codigo_cego IN ({','.join('?' * len(codigos))})"
        args += list(codigos)
    rows = con.execute(sql + " ORDER BY codigo_cego", args).fetchall()
    if refazer:
        return [r[0] for r in rows]
    julgadas = {r[0] for r in con.execute("SELECT run_id FROM julgamentos_gerais WHERE avaliador = ?", (JUIZ,))}
    return [r[0] for r in rows if r[0] not in julgadas]


def check_frozen(path, cfg):
    path = Path(path)
    if not path.exists():
        raise FrozenMismatch(f"{path} não existe; congele o juiz antes de julgar o conjunto final")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("prompt_sha256") != cfg.prompt_sha256 or data.get("parametros") != cfg.parametros():
        raise FrozenMismatch("prompt ou parâmetros do juiz diferem do congelamento")


def freeze(project, cfg, path):
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=project.root, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "desconhecido"
    data = {
        "gerado_em": now(),
        "git_commit": commit,
        "prompt": project.config["juiz"]["prompt"],
        "prompt_sha256": cfg.prompt_sha256,
        "parametros": cfg.parametros(),
    }
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return data


def judge_runs(db_path, casos_dir, cfg, client, conjunto, paralelo=4, teto_usd=None, refazer=False, codigos=None,
               out=print):
    con = sqlite3.connect(db_path, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        ensure_tables(con)
        con.commit()
        ids = pending_runs(con, conjunto, refazer, codigos)
        requests = [build_request(con, run_id, casos_dir) for run_id in ids]
        gasto_inicial = spent(con)
    finally:
        con.close()
    out(f"{len(requests)} execuções a julgar; gasto anterior do juiz neste banco: US$ {gasto_inicial:.4f}.")
    lock = threading.Lock()
    estado = {"gasto": gasto_inicial, "ok": 0, "falhas": 0, "parado": False}

    def run_one(request):
        with lock:
            if teto_usd is not None and estado["gasto"] >= teto_usd:
                estado["parado"] = True
                return request, None, []
        verdict, attempts = call_judge(client, cfg, request)
        custo = sum(a["llm"].custo_usd for a in attempts if a["llm"])
        with lock:
            estado["gasto"] += custo
            wcon = sqlite3.connect(db_path, timeout=30)
            try:
                with wcon:
                    save_attempts(wcon, request["run_id"], cfg, attempts)
                    if verdict is not None:
                        save_verdict(wcon, request["run_id"], verdict, cfg)
            finally:
                wcon.close()
        return request, verdict, attempts

    with ThreadPoolExecutor(max_workers=max(1, paralelo)) as pool:
        futures = [pool.submit(run_one, r) for r in requests]
        for n, fut in enumerate(as_completed(futures), 1):
            request, verdict, attempts = fut.result()
            if not attempts:
                continue
            if verdict is None:
                estado["falhas"] += 1
                out(f"[{n}/{len(requests)}] sem julgamento válido após {len(attempts)} tentativas: {attempts[-1]['erro']}")
            else:
                estado["ok"] += 1
                out(f"[{n}/{len(requests)}] {verdict['resultado']} ({len(attempts)} tentativa(s))")
    if estado["parado"]:
        out(f"Teto de US$ {teto_usd:.2f} atingido; execuções restantes ficaram sem julgamento.")
    out(f"Julgadas: {estado['ok']}; sem julgamento válido: {estado['falhas']}; gasto total do juiz neste banco:"
        f" US$ {estado['gasto']:.4f}.")
    return estado
