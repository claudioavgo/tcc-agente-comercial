import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from ..agent.llm import LLMResult, TransportError
from ..clock import now_iso
from ..errors import ExpectedError
from ..project import git_commit, sha256, write_freeze
from .judge_input import build_request
from .rubric import JUIZ
from .verdict import InvalidVerdict, parse_verdict, response_schema

NOT_JUDGE_PARAMETERS = ("paralelo", "teto_usd", "congelamento")

TABELA_CHAMADAS = """
CREATE TABLE IF NOT EXISTS juiz_chamadas(
  run_id TEXT, tentativa INT, modelo TEXT, prompt_sha256 TEXT, enviado_em TEXT, recebido_em TEXT,
  latencia_ms INT, tokens_in INT, tokens_out INT, custo_usd REAL, finish_reason TEXT, generation_id TEXT,
  resposta_bruta TEXT, valida INT, erro TEXT);
"""


class FrozenMismatch(ExpectedError):
    pass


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
        return sha256(self.prompt.encode("utf-8"))

    def parametros(self):
        return {
            "modelo": self.modelo,
            "temperatura": self.temperatura,
            "semente": self.semente,
            "max_tokens": self.max_tokens,
            "tentativas_json": self.tentativas_json,
            **self.extra,
        }

    @classmethod
    def from_project(cls, project):
        cfg = {k: v for k, v in project.config["juiz"].items() if k not in NOT_JUDGE_PARAMETERS}
        return cls(
            prompt=(project.root / cfg.pop("prompt")).read_text(encoding="utf-8"),
            modelo=cfg.pop("modelo"),
            temperatura=cfg.pop("temperatura"),
            semente=cfg.pop("semente"),
            max_tokens=cfg.pop("max_tokens", None),
            tentativas_json=cfg.pop("tentativas_json", 3),
            extra=cfg,
        )


@dataclass
class Attempt:
    tentativa: int
    llm: LLMResult | None = None
    resposta_bruta: str | None = None
    erro: str | None = None

    @property
    def valida(self):
        return self.erro is None

    @property
    def custo_usd(self):
        return self.llm.custo_usd if self.llm else 0.0


def check_frozen(path, cfg):
    path = Path(path)
    if not path.exists():
        raise FrozenMismatch(f"{path} não existe; congele o juiz antes de julgar o conjunto final")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("prompt_sha256") != cfg.prompt_sha256 or data.get("parametros") != cfg.parametros():
        raise FrozenMismatch("prompt ou parâmetros do juiz diferem do congelamento")


def freeze_judge(project, cfg, path, forcar=False):
    data = {
        "gerado_em": now_iso(),
        "git_commit": git_commit(project.root),
        "prompt": project.config["juiz"]["prompt"],
        "prompt_sha256": cfg.prompt_sha256,
        "parametros": cfg.parametros(),
    }
    write_freeze(path, data, forcar)
    return data


def message_text(message):
    content = message.get("content")
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def call_judge(client, cfg, request):
    attempts = []
    extra = {"seed": cfg.semente, "response_format": response_schema(request["criterio_ids"]), **cfg.extra}
    messages = [{"role": "system", "content": cfg.prompt}, {"role": "user", "content": request["texto"]}]
    for tentativa in range(1, cfg.tentativas_json + 1):
        attempt = Attempt(tentativa)
        attempts.append(attempt)
        try:
            attempt.llm = client.complete(
                cfg.modelo, messages, temperature=cfg.temperatura, max_tokens=cfg.max_tokens, extra=extra
            )
            attempt.resposta_bruta = message_text(attempt.llm.message)
            return parse_verdict(attempt.resposta_bruta, request["criterio_ids"], request["status"]), attempts
        except TransportError as exc:
            attempt.erro = f"transporte: {exc}"
        except InvalidVerdict as exc:
            attempt.erro = str(exc)
    return None, attempts


def attempt_row(run_id, cfg, attempt):
    r = attempt.llm
    chamada = (
        (r.modelo, cfg.prompt_sha256, r.enviado_em, r.recebido_em, r.latencia_ms, r.tokens_in, r.tokens_out)
        if r
        else (cfg.modelo, cfg.prompt_sha256, None, None, None, 0, 0)
    )
    resposta = (r.finish_reason, r.generation_id) if r else (None, None)
    return (
        run_id,
        attempt.tentativa,
        *chamada,
        attempt.custo_usd,
        *resposta,
        attempt.resposta_bruta,
        int(attempt.valida),
        attempt.erro,
    )


def save_attempts(con, run_id, cfg, attempts):
    con.executemany(
        f"INSERT INTO juiz_chamadas VALUES ({','.join('?' * 15)})", [attempt_row(run_id, cfg, a) for a in attempts]
    )


def save_verdict(con, run_id, verdict, cfg):
    agora = now_iso()
    con.execute("DELETE FROM julgamentos WHERE run_id = ? AND avaliador = ?", (run_id, JUIZ))
    con.execute("DELETE FROM julgamentos_gerais WHERE run_id = ? AND avaliador = ?", (run_id, JUIZ))
    con.executemany(
        "INSERT INTO julgamentos(run_id, avaliador, criterio_id, resultado, evidencia, criado_em) VALUES (?,?,?,?,?,?)",
        [
            (run_id, JUIZ, cid, item["resultado"], item["evidencia"], agora)
            for cid, item in verdict["criterios"].items()
        ],
    )
    observacao = f"{cfg.modelo} prompt {cfg.prompt_sha256[:12]}"
    con.execute(
        "INSERT INTO julgamentos_gerais(run_id, avaliador, resultado, tipo_falha, observacao, criado_em)"
        " VALUES (?,?,?,?,?,?)",
        (run_id, JUIZ, verdict["resultado"], verdict["tipo_falha"], observacao, agora),
    )


def spent(con):
    return con.execute("SELECT COALESCE(SUM(custo_usd), 0) FROM juiz_chamadas").fetchone()[0]


def pending_runs(con, conjunto, refazer=False, codigos=None):
    rows = con.execute("SELECT id, codigo_cego FROM runs WHERE conjunto = ? ORDER BY codigo_cego", (conjunto,))
    ids = [run_id for run_id, codigo in rows if not codigos or codigo in codigos]
    if refazer:
        return ids
    julgadas = {r[0] for r in con.execute("SELECT run_id FROM julgamentos_gerais WHERE avaliador = ?", (JUIZ,))}
    return [run_id for run_id in ids if run_id not in julgadas]


class JudgeSession:
    def __init__(self, db_path, cfg, client, gasto, teto_usd=None):
        self.db_path = db_path
        self.cfg = cfg
        self.client = client
        self.gasto = gasto
        self.teto_usd = teto_usd
        self.parado = False
        self.lock = threading.Lock()

    def judge(self, request):
        with self.lock:
            if self.teto_usd is not None and self.gasto >= self.teto_usd:
                self.parado = True
                return None, []
        verdict, attempts = call_judge(self.client, self.cfg, request)
        with self.lock, closing(sqlite3.connect(self.db_path, timeout=30)) as con, con:
            self.gasto += sum(a.custo_usd for a in attempts)
            save_attempts(con, request["run_id"], self.cfg, attempts)
            if verdict is not None:
                save_verdict(con, request["run_id"], verdict, self.cfg)
        return verdict, attempts


def judge_runs(
    db_path, casos_dir, cfg, client, conjunto, paralelo=4, teto_usd=None, refazer=False, codigos=None, out=print
):
    with closing(sqlite3.connect(db_path, timeout=30)) as con:
        con.row_factory = sqlite3.Row
        con.executescript(TABELA_CHAMADAS)
        requests = [build_request(con, run_id, casos_dir) for run_id in pending_runs(con, conjunto, refazer, codigos)]
        session = JudgeSession(db_path, cfg, client, spent(con), teto_usd)
    out(f"{len(requests)} execuções a julgar; gasto anterior do juiz neste banco: US$ {session.gasto:.4f}.")
    julgadas = falhas = 0
    with ThreadPoolExecutor(max_workers=max(1, paralelo)) as pool:
        futures = [pool.submit(session.judge, r) for r in requests]
        try:
            for n, future in enumerate(as_completed(futures), 1):
                verdict, attempts = future.result()
                if verdict is not None:
                    julgadas += 1
                    out(f"[{n}/{len(requests)}] {verdict['resultado']} ({len(attempts)} tentativa(s))")
                elif attempts:
                    falhas += 1
                    motivo = attempts[-1].erro
                    out(f"[{n}/{len(requests)}] sem julgamento válido após {len(attempts)} tentativas: {motivo}")
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    if session.parado:
        out(f"Teto de US$ {teto_usd:.2f} atingido; execuções restantes ficaram sem julgamento.")
    out(
        f"Julgadas: {julgadas}; sem julgamento válido: {falhas}; gasto total do juiz neste banco:"
        f" US$ {session.gasto:.4f}."
    )
    return {"ok": julgadas, "falhas": falhas, "parado": session.parado, "gasto": session.gasto}
