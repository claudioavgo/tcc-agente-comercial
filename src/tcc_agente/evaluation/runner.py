import json
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from ..agent.llm import TransportError
from ..agent.tools import Toolbox
from ..clock import now_iso
from ..errors import ExpectedError
from ..project import git_commit
from . import db
from .checks import run_checks
from .customer import Customer, ScriptedCustomer

VERSOES = ("completo", "referencia")
ROTEIRO_FIXO = "roteiro-fixo"


def model_slug(modelo):
    return modelo.split("/")[-1]


def run_id(caso_id, versao, modelo, repeticao):
    return f"{caso_id}__{versao}__{model_slug(modelo)}__r{repeticao}"


@dataclass
class Job:
    caso: dict
    case_file: Path
    versao: str
    modelo: str
    repeticao: int

    @property
    def id(self):
        return run_id(self.caso["id"], self.versao, self.modelo, self.repeticao)


@dataclass
class Outcome:
    status: str
    motivo_fim: str
    erro: str | None = None


class Recorder:
    def __init__(self):
        self.messages = []
        self.tool_calls = []
        self.llm_calls = []

    @property
    def agent_messages(self):
        return [m for m in self.messages if m["papel"] == "agente"]

    def calls_by(self, papel):
        return [result for quem, result in self.llm_calls if quem == papel]

    def message(self, papel, conteudo, **extra):
        self.messages.append({"idx": len(self.messages), "papel": papel, "conteudo": conteudo, **extra})
        return self.messages[-1]["idx"]

    def opening(self, texto):
        self.message(
            "cliente",
            texto,
            enviado_em=now_iso(),
            recebido_em=now_iso(),
            latencia_ms=0,
            tokens_in=0,
            tokens_out=0,
        )

    def agent_turn(self, turn):
        for call in turn.chamadas:
            self.tool_call(call)
        self.llm_calls.extend(("agente", r) for r in turn.llm)
        self.message(
            "agente",
            turn.texto,
            enviado_em=turn.enviado_em,
            recebido_em=turn.recebido_em,
            latencia_ms=turn.latencia_ms,
            tokens_in=turn.tokens_in,
            tokens_out=turn.tokens_out,
        )

    def tool_call(self, call):
        registro = {"nome": call.nome, "argumentos": call.argumentos_json, "resultado": call.resultado}
        msg_idx = self.message(
            "ferramenta",
            json.dumps(registro, ensure_ascii=False),
            enviado_em=call.enviado_em,
            recebido_em=call.recebido_em,
            latencia_ms=call.latencia_ms,
            tokens_in=0,
            tokens_out=0,
        )
        self.tool_calls.append(
            {
                "idx": len(self.tool_calls),
                "msg_idx": msg_idx,
                "nome": call.nome,
                "argumentos_json": call.argumentos_json,
                "resultado": call.resultado,
                "ok": call.ok,
                "erro": call.erro,
            }
        )

    def customer_reply(self, reply):
        self.llm_calls.extend(("cliente", r) for r in reply.chamadas)
        if reply.fim and not reply.texto:
            return
        self.message(
            "cliente",
            reply.texto,
            enviado_em=reply.chamadas[0].enviado_em if reply.chamadas else None,
            recebido_em=reply.chamadas[-1].recebido_em if reply.chamadas else None,
            latencia_ms=sum(r.latencia_ms for r in reply.chamadas),
            tokens_in=sum(r.tokens_in for r in reply.chamadas),
            tokens_out=sum(r.tokens_out for r in reply.chamadas),
        )


def is_scripted(caso):
    return "mensagens" in caso["cliente"]


def build_customer(caso, project, client):
    if is_scripted(caso):
        return ScriptedCustomer(caso["cliente"]["mensagens"])
    cfg = project.config["cliente"]
    return Customer(
        client,
        project.config["modelos"]["cliente"],
        project.read_text("prompt_cliente"),
        caso["cliente"],
        temperature=cfg.get("temperatura"),
        max_tokens=cfg.get("max_tokens"),
    )


def converse(agent, customer, rec, max_turnos):
    texto = customer.first()
    rec.opening(texto)
    turnos = 0
    while True:
        turn = agent.respond(texto)
        turnos += 1
        rec.agent_turn(turn)
        if turn.encaminhou:
            return Outcome("concluida", "encaminhamento")
        if turnos >= max_turnos:
            return Outcome("concluida", "limite_turnos")
        reply = customer.reply(turn.texto)
        rec.customer_reply(reply)
        if reply.fim:
            return Outcome("concluida", "cliente_fim")
        if reply.vazia:
            return Outcome("interrompida", "cliente_sem_resposta")
        texto = reply.texto


def attempt(agent, customer, rec, max_turnos):
    try:
        return converse(agent, customer, rec, max_turnos)
    except TransportError as exc:
        return Outcome("erro", "erro_transporte", str(exc))
    except Exception as exc:
        detalhe = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-1500:]}"
        return Outcome("erro", "erro_interno", detalhe)


def execute_job(job, project, client, db_path, lock, commit):
    catalog = project.catalog_for(job.caso)
    toolbox = Toolbox(catalog, job.caso.get("ambiente"), validar=job.versao == "completo")
    agent = project.new_agent(client, job.modelo, toolbox)
    customer = build_customer(job.caso, project, client)
    rec = Recorder()
    inicio = now_iso()
    outcome = attempt(agent, customer, rec, project.config["agente"].get("max_turnos", 12))
    record = {
        "run": run_row(job, project, rec, outcome, inicio, commit),
        "messages": rec.messages,
        "tool_calls": rec.tool_calls,
        "transacoes": [transaction_row(t) for t in toolbox.gateway.criadas_na_sessao()],
        "encaminhamentos": toolbox.encaminhamentos,
        "llm_calls": rec.llm_calls,
    }
    with lock, db.session(db_path) as con:
        db.save_run(con, record)
        if outcome.status == "concluida":
            db.save_checks(con, job.id, run_checks(job.caso, db.load_run(con, job.id), catalog))
    return record["run"]


def run_row(job, project, rec, outcome, inicio, commit):
    agente, cliente = rec.calls_by("agente"), rec.calls_by("cliente")
    return {
        "id": job.id,
        "caso_id": job.caso["id"],
        "conjunto": job.caso.get("conjunto"),
        "grupo": job.caso.get("grupo"),
        "versao": job.versao,
        "modelo_agente": job.modelo,
        "modelo_cliente": ROTEIRO_FIXO if is_scripted(job.caso) else project.config["modelos"]["cliente"],
        "repeticao": job.repeticao,
        "status": outcome.status,
        "motivo_fim": outcome.motivo_fim,
        "inicio": inicio,
        "fim": now_iso(),
        "turnos": len(rec.agent_messages),
        "tokens_in": sum(r.tokens_in for r in agente),
        "tokens_out": sum(r.tokens_out for r in agente),
        "custo_usd": round(sum(r.custo_usd for r in agente), 6),
        "tempo_resposta_total_ms": sum(m["latencia_ms"] or 0 for m in rec.agent_messages),
        "git_commit": commit,
        "config_hash": project.config_hash(job.case_file),
        "tokens_in_cliente": sum(r.tokens_in for r in cliente),
        "tokens_out_cliente": sum(r.tokens_out for r in cliente),
        "custo_cliente_usd": round(sum(r.custo_usd for r in cliente), 6),
        "erro": outcome.erro,
    }


def transaction_row(transacao):
    return {
        "transacao_id": transacao.transacao_id,
        "curso_id": transacao.curso_id,
        "preco": transacao.preco,
        "parcelas": transacao.parcelas,
        "cupom": transacao.cupom,
        "email": transacao.email,
        "historico": transacao.historico,
    }


def build_jobs(project, conjunto, versoes, modelos, repeticoes, casos=None):
    cases = project.load_cases(conjunto)
    if casos:
        missing = set(casos) - {caso["id"] for caso, _ in cases}
        if missing:
            raise ExpectedError(f"casos não encontrados: {', '.join(sorted(missing))}")
        cases = [(caso, f) for caso, f in cases if caso["id"] in casos]
    return [
        Job(caso, f, versao, modelo, repeticao)
        for caso, f in cases
        for versao in versoes
        for modelo in modelos
        for repeticao in range(1, repeticoes + 1)
    ]


def resolve_models(project, modelo):
    if modelo in (None, "all"):
        return list(project.config["modelos"]["agente"])
    return [m.strip() for m in modelo.split(",")]


def resolve_versions(versao):
    if versao in (None, "all", "ambas"):
        return list(VERSOES)
    versoes = [v.strip() for v in versao.split(",")]
    for v in versoes:
        if v not in VERSOES:
            raise ExpectedError(f"versão inválida: {v}")
    return versoes


def total_cost(run):
    return run["custo_usd"] + (run["custo_cliente_usd"] or 0)


def progress_line(n, total, run):
    erro = f" | {run['erro'].splitlines()[0][:160]}" if run["erro"] else ""
    return (
        f"[{n}/{total}] {run['id']}: {run['status']} ({run['motivo_fim']}), {run['turnos']} turnos, "
        f"{run['tempo_resposta_total_ms'] / 1000:.1f}s, US$ {total_cost(run):.4f}{erro}"
    )


def pending_jobs(jobs, db_path):
    if not db_path.exists():
        return jobs
    with db.session(db_path) as con:
        return [job for job in jobs if db.run_status(con, job.id) != "concluida"]


def run(project, conjunto, versao, modelo, repeticoes, casos=None, paralelo=None, db_path=None, client=None, out=print):
    db_path = Path(db_path or project.path("db"))
    jobs = build_jobs(project, conjunto, resolve_versions(versao), resolve_models(project, modelo), repeticoes, casos)
    pending = pending_jobs(jobs, db_path)
    out(f"{len(jobs)} execuções planejadas, {len(jobs) - len(pending)} já concluídas, {len(pending)} a executar.")
    if not pending:
        return []
    client = client or project.client()
    commit = git_commit(project.root)
    lock = threading.Lock()
    workers = max(1, paralelo or project.config.get("runner", {}).get("paralelo", 4))
    resultados = []
    inicio = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(execute_job, job, project, client, db_path, lock, commit) for job in pending]
        try:
            for n, future in enumerate(as_completed(futures), 1):
                resultados.append(future.result())
                out(progress_line(n, len(pending), resultados[-1]))
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    erros = sum(r["status"] != "concluida" for r in resultados)
    out(
        f"Fim: {len(resultados)} execuções em {time.perf_counter() - inicio:.0f}s, {erros} não concluídas, "
        f"custo US$ {sum(map(total_cost, resultados)):.4f}."
    )
    return resultados


def recheck(project, db_path=None):
    recalculadas = 0
    with db.session(db_path or project.path("db")) as con:
        for row in con.execute("SELECT id, caso_id FROM runs WHERE status = 'concluida'").fetchall():
            caso, _ = project.find_case(row["caso_id"])
            if caso is None:
                continue
            results = run_checks(caso, db.load_run(con, row["id"]), project.catalog_for(caso))
            db.save_checks(con, row["id"], results)
            recalculadas += 1
    return recalculadas
