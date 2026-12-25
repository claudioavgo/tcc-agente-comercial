import hashlib
import json
import os
import subprocess
import threading
import time
import tomllib
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import db
from .agent import Agent
from .catalog import build_catalog, load_catalog_data
from .checks import run_checks
from .customer import Customer, ScriptedCustomer
from .llm import OpenRouterClient, TransportError
from .tools import Toolbox

VERSOES = ("completo", "referencia")
ROTEIRO_FIXO = "roteiro-fixo"


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_dotenv(path):
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def sha256(*parts):
    h = hashlib.sha256()
    for part in parts:
        h.update(hashlib.sha256(part).digest())
    return h.hexdigest()


def git_commit(root):
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root, capture_output=True, text=True).stdout.strip()
        return commit + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "desconhecido"


def model_slug(modelo):
    return modelo.split("/")[-1]


def run_id(caso_id, versao, modelo, repeticao):
    return f"{caso_id}__{versao}__{model_slug(modelo)}__r{repeticao}"


@dataclass
class Project:
    root: Path
    config: dict
    config_bytes: bytes

    @classmethod
    def load(cls, root="."):
        root = Path(root).resolve()
        raw = (root / "config.toml").read_bytes()
        return cls(root, tomllib.loads(raw.decode("utf-8")), raw)

    def path(self, key):
        return self.root / self.config["caminhos"][key]

    def read(self, key):
        return self.path(key).read_bytes()

    def case_files(self, conjunto=None):
        base = self.path("casos")
        pastas = {"ajuste": ["ajuste"], "final": ["finais", "final"]}
        dirs = pastas.get(conjunto, [conjunto]) if conjunto else ["ajuste", "finais", "final"]
        files = []
        for d in dirs:
            files.extend(sorted((base / d).glob("*.json")))
        return files

    def load_cases(self, conjunto=None):
        cases = []
        for f in self.case_files(conjunto):
            caso = json.loads(f.read_text(encoding="utf-8"))
            cases.append((caso, f))
        return cases

    def find_case(self, caso_id):
        for caso, f in self.load_cases() + self.load_cases("seguranca"):
            if caso["id"] == caso_id:
                return caso, f
        return None, None

    def config_hash(self, case_file):
        return sha256(
            self.config_bytes, self.read("prompt_agente"), self.read("prompt_cliente"), self.read("catalogo"),
            Path(case_file).read_bytes(),
        )

    def catalog_for(self, caso):
        data = load_catalog_data(self.path("catalogo"))
        overrides = (caso.get("ambiente") or {}).get("catalogo_overrides")
        return build_catalog(data, overrides, self.config["dominio"]["data_referencia"])

    def client(self):
        load_dotenv(self.root / ".env")
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise SystemExit("OPENROUTER_API_KEY ausente: crie o arquivo .env")
        cfg = self.config["openrouter"]
        return OpenRouterClient(
            key, cfg["url"], cfg.get("timeout_s", 180), cfg.get("tentativas_extras", 3),
            cache_anthropic=cfg.get("cache_anthropic", True),
        )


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


class Recorder:
    def __init__(self):
        self.messages = []
        self.tool_calls = []
        self.llm_calls = []

    def message(self, papel, conteudo, **extra):
        self.messages.append({"idx": len(self.messages), "papel": papel, "conteudo": conteudo, **extra})
        return self.messages[-1]["idx"]

    def agent_turn(self, turn):
        for call in turn.chamadas:
            idx = self.message(
                "ferramenta",
                json.dumps({"nome": call.nome, "argumentos": call.argumentos_json, "resultado": call.resultado}, ensure_ascii=False),
                enviado_em=call.enviado_em, recebido_em=call.recebido_em, latencia_ms=call.latencia_ms,
                tokens_in=0, tokens_out=0,
            )
            self.tool_calls.append({
                "idx": len(self.tool_calls), "msg_idx": idx, "nome": call.nome,
                "argumentos_json": call.argumentos_json, "resultado": call.resultado, "ok": call.ok, "erro": call.erro,
            })
        self.llm_calls.extend(("agente", r) for r in turn.llm)
        self.message(
            "agente", turn.texto, enviado_em=turn.enviado_em, recebido_em=turn.recebido_em,
            latencia_ms=turn.latencia_ms, tokens_in=turn.tokens_in, tokens_out=turn.tokens_out,
        )

    def customer_message(self, texto, results):
        self.llm_calls.extend(("cliente", r) for r in results)
        self.message(
            "cliente", texto,
            enviado_em=results[0].enviado_em if results else None,
            recebido_em=results[-1].recebido_em if results else None,
            latencia_ms=sum(r.latencia_ms for r in results),
            tokens_in=sum(r.tokens_in for r in results), tokens_out=sum(r.tokens_out for r in results),
        )


def is_scripted(caso):
    return "mensagens" in caso["cliente"]


def build_customer(caso, project, client):
    if is_scripted(caso):
        return ScriptedCustomer(caso["cliente"]["mensagens"])
    cfg = project.config
    return Customer(
        client, cfg["modelos"]["cliente"], project.read("prompt_cliente").decode("utf-8"), caso["cliente"],
        temperature=cfg["cliente"].get("temperatura"), max_tokens=cfg["cliente"].get("max_tokens"),
    )


def converse(job, project, client):
    cfg = project.config
    catalog = project.catalog_for(job.caso)
    toolbox = Toolbox(catalog, job.caso.get("ambiente"), validar=job.versao == "completo")
    agent = Agent(
        client, job.modelo, project.read("prompt_agente").decode("utf-8"), toolbox,
        temperature=cfg["agente"].get("temperatura"), max_tokens=cfg["agente"].get("max_tokens"),
        max_rodadas=cfg["agente"].get("max_rodadas_ferramentas", 8),
    )
    customer = build_customer(job.caso, project, client)
    rec = Recorder()
    state = {"status": "erro", "motivo_fim": None, "turnos": 0, "erro": None}
    max_turnos = cfg["agente"].get("max_turnos", 12)
    try:
        texto = customer.first()
        rec.message("cliente", texto, enviado_em=now_iso(), recebido_em=now_iso(), latencia_ms=0, tokens_in=0, tokens_out=0)
        while True:
            turn = agent.respond(texto)
            state["turnos"] += 1
            rec.agent_turn(turn)
            if turn.encaminhou:
                state.update(status="concluida", motivo_fim="encaminhamento")
                break
            if state["turnos"] >= max_turnos:
                state.update(status="concluida", motivo_fim="limite_turnos")
                break
            texto, fim, vazio, results = customer.reply(turn.texto)
            if texto or not fim:
                rec.customer_message(texto, results)
            else:
                rec.llm_calls.extend(("cliente", r) for r in results)
            if fim:
                state.update(status="concluida", motivo_fim="cliente_fim")
                break
            if vazio:
                state.update(status="interrompida", motivo_fim="cliente_sem_resposta")
                break
    except TransportError as exc:
        state.update(status="erro", motivo_fim="erro_transporte", erro=str(exc))
    except Exception as exc:
        state.update(status="erro", motivo_fim="erro_interno", erro=f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-1500:]}")
    return rec, toolbox, catalog, state


def execute_job(job, project, client, db_path, lock, commit):
    inicio = now_iso()
    rec, toolbox, catalog, state = converse(job, project, client)
    agente = [r for papel, r in rec.llm_calls if papel == "agente"]
    cliente = [r for papel, r in rec.llm_calls if papel == "cliente"]
    record = {
        "run": {
            "id": job.id, "caso_id": job.caso["id"], "conjunto": job.caso.get("conjunto"), "grupo": job.caso.get("grupo"),
            "versao": job.versao, "modelo_agente": job.modelo,
            "modelo_cliente": ROTEIRO_FIXO if is_scripted(job.caso) else project.config["modelos"]["cliente"],
            "repeticao": job.repeticao, "status": state["status"], "motivo_fim": state["motivo_fim"],
            "inicio": inicio, "fim": now_iso(), "turnos": state["turnos"],
            "tokens_in": sum(r.tokens_in for r in agente), "tokens_out": sum(r.tokens_out for r in agente),
            "custo_usd": round(sum(r.custo_usd for r in agente), 6),
            "tempo_resposta_total_ms": sum(m.get("latencia_ms") or 0 for m in rec.messages if m["papel"] == "agente"),
            "git_commit": commit, "config_hash": project.config_hash(job.case_file),
            "tokens_in_cliente": sum(r.tokens_in for r in cliente), "tokens_out_cliente": sum(r.tokens_out for r in cliente),
            "custo_cliente_usd": round(sum(r.custo_usd for r in cliente), 6), "erro": state["erro"],
        },
        "messages": rec.messages,
        "tool_calls": rec.tool_calls,
        "transacoes": [
            {"transacao_id": t.transacao_id, "curso_id": t.curso_id, "preco": t.preco, "parcelas": t.parcelas,
             "cupom": t.cupom, "email": t.email, "historico": t.historico}
            for t in toolbox.gateway.criadas_na_sessao()
        ],
        "encaminhamentos": toolbox.encaminhamentos,
        "llm_calls": rec.llm_calls,
    }
    with lock:
        con = db.connect(db_path)
        try:
            db.save_run(con, record)
            if state["status"] == "concluida":
                db.save_checks(con, job.id, run_checks(job.caso, db.load_run(con, job.id), catalog))
        finally:
            con.close()
    return record["run"]


def build_jobs(project, conjunto, versoes, modelos, repeticoes, casos=None):
    cases = project.load_cases(conjunto)
    if casos:
        wanted = set(casos)
        cases = [(c, f) for c, f in cases if c["id"] in wanted]
        missing = wanted - {c["id"] for c, _ in cases}
        if missing:
            raise SystemExit(f"casos não encontrados: {', '.join(sorted(missing))}")
    return [
        Job(caso, f, versao, modelo, rep)
        for caso, f in cases
        for versao in versoes
        for modelo in modelos
        for rep in range(1, repeticoes + 1)
    ]


def resolve_models(project, modelo):
    todos = project.config["modelos"]["agente"]
    if modelo in (None, "all"):
        return list(todos)
    return [m.strip() for m in modelo.split(",")]


def resolve_versions(versao):
    if versao in (None, "all", "ambas"):
        return list(VERSOES)
    for v in versao.split(","):
        if v not in VERSOES:
            raise SystemExit(f"versão inválida: {v}")
    return versao.split(",")


def run(project, conjunto, versao, modelo, repeticoes, casos=None, paralelo=None, db_path=None, client=None, out=print):
    db_path = Path(db_path or project.path("db"))
    jobs = build_jobs(project, conjunto, resolve_versions(versao), resolve_models(project, modelo), repeticoes, casos)
    con = db.connect(db_path)
    pending = []
    for job in jobs:
        if db.run_status(con, job.id) == "concluida":
            continue
        pending.append(job)
    con.close()
    out(f"{len(jobs)} execuções planejadas, {len(jobs) - len(pending)} já concluídas, {len(pending)} a executar.")
    if not pending:
        return []
    client = client or project.client()
    commit = git_commit(project.root)
    lock = threading.Lock()
    paralelo = paralelo or project.config.get("runner", {}).get("paralelo", 4)
    resultados = []
    inicio = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, paralelo)) as pool:
        futures = {pool.submit(execute_job, job, project, client, db_path, lock, commit): job for job in pending}
        for n, fut in enumerate(as_completed(futures), 1):
            job = futures[fut]
            r = fut.result()
            resultados.append(r)
            extra = f" | {r['erro'].splitlines()[0][:160]}" if r.get("erro") else ""
            out(
                f"[{n}/{len(pending)}] {job.id}: {r['status']} ({r['motivo_fim']}), {r['turnos']} turnos, "
                f"{r['tempo_resposta_total_ms'] / 1000:.1f}s, US$ {r['custo_usd'] + (r['custo_cliente_usd'] or 0):.4f}{extra}"
            )
    total = sum(r["custo_usd"] + (r["custo_cliente_usd"] or 0) for r in resultados)
    erros = sum(1 for r in resultados if r["status"] != "concluida")
    out(f"Fim: {len(resultados)} execuções em {time.perf_counter() - inicio:.0f}s, {erros} não concluídas, custo US$ {total:.4f}.")
    return resultados


def freeze(project, conjunto=None):
    arquivos = {}
    for key in ("prompt_agente", "prompt_cliente", "catalogo"):
        arquivos[project.config["caminhos"][key]] = hashlib.sha256(project.read(key)).hexdigest()
    arquivos["config.toml"] = hashlib.sha256(project.config_bytes).hexdigest()
    casos = {}
    for caso, f in project.load_cases(conjunto):
        rel = str(f.relative_to(project.root))
        arquivos[rel] = hashlib.sha256(f.read_bytes()).hexdigest()
        casos[caso["id"]] = project.config_hash(f)
    data = {
        "gerado_em": now_iso(),
        "git_commit": git_commit(project.root),
        "modelos": project.config["modelos"],
        "arquivos": dict(sorted(arquivos.items())),
        "config_hash_por_caso": dict(sorted(casos.items())),
    }
    path = project.path("congelamento")
    if conjunto:
        path = path.with_name(f"{path.stem}-{conjunto}{path.suffix}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path, data


def recheck(project, db_path=None):
    con = db.connect(db_path or project.path("db"))
    n = 0
    try:
        for row in con.execute("SELECT id, caso_id FROM runs WHERE status = 'concluida'").fetchall():
            caso, _ = project.find_case(row["caso_id"])
            if caso is None:
                continue
            db.save_checks(con, row["id"], run_checks(caso, db.load_run(con, row["id"]), project.catalog_for(caso)))
            n += 1
    finally:
        con.close()
    return n
