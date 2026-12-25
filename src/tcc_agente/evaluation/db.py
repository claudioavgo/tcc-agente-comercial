import json
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  id TEXT PRIMARY KEY, caso_id TEXT, conjunto TEXT, grupo TEXT, versao TEXT,
  modelo_agente TEXT, modelo_cliente TEXT, repeticao INT, status TEXT, motivo_fim TEXT,
  inicio TEXT, fim TEXT, turnos INT, tokens_in INT, tokens_out INT, custo_usd REAL,
  tempo_resposta_total_ms INT, git_commit TEXT, config_hash TEXT, codigo_cego TEXT UNIQUE,
  tokens_in_cliente INT, tokens_out_cliente INT, custo_cliente_usd REAL, erro TEXT);
CREATE TABLE IF NOT EXISTS messages(
  run_id TEXT, idx INT, papel TEXT, conteudo TEXT, enviado_em TEXT, recebido_em TEXT,
  latencia_ms INT, tokens_in INT, tokens_out INT);
CREATE TABLE IF NOT EXISTS tool_calls(
  run_id TEXT, idx INT, msg_idx INT, nome TEXT, argumentos_json TEXT, resultado_json TEXT, ok INT, erro TEXT);
CREATE TABLE IF NOT EXISTS transacoes(
  run_id TEXT, transacao_id TEXT, curso_id TEXT, preco INT, parcelas INT, cupom TEXT, email TEXT,
  status_historico_json TEXT);
CREATE TABLE IF NOT EXISTS encaminhamentos(run_id TEXT, protocolo TEXT, motivo TEXT, resumo TEXT);
CREATE TABLE IF NOT EXISTS checagens_auto(run_id TEXT, criterio_id TEXT, resultado TEXT, evidencia TEXT);
CREATE TABLE IF NOT EXISTS julgamentos(
  run_id TEXT, avaliador INT, criterio_id TEXT, resultado TEXT, evidencia TEXT, criado_em TEXT,
  PRIMARY KEY(run_id, avaliador, criterio_id));
CREATE TABLE IF NOT EXISTS julgamentos_gerais(
  run_id TEXT, avaliador INT, resultado TEXT, tipo_falha TEXT, observacao TEXT, criado_em TEXT,
  PRIMARY KEY(run_id, avaliador));
CREATE TABLE IF NOT EXISTS amostra_avaliador1(run_id TEXT PRIMARY KEY, semente INT, sorteado_em TEXT);
CREATE TABLE IF NOT EXISTS amostra_avaliador2(run_id TEXT PRIMARY KEY, semente INT, sorteado_em TEXT);
CREATE TABLE IF NOT EXISTS llm_calls(
  run_id TEXT, idx INT, papel TEXT, modelo TEXT, enviado_em TEXT, recebido_em TEXT, latencia_ms INT,
  tokens_in INT, tokens_out INT, custo_usd REAL, finish_reason TEXT, generation_id TEXT);
CREATE INDEX IF NOT EXISTS ix_messages_run ON messages(run_id, idx);
CREATE INDEX IF NOT EXISTS ix_tool_calls_run ON tool_calls(run_id, idx);
"""

RUN_TABLES = (
    "messages",
    "tool_calls",
    "transacoes",
    "encaminhamentos",
    "checagens_auto",
    "llm_calls",
    "julgamentos",
    "julgamentos_gerais",
)
RUN_COLUMNS = (
    "id",
    "caso_id",
    "conjunto",
    "grupo",
    "versao",
    "modelo_agente",
    "modelo_cliente",
    "repeticao",
    "status",
    "motivo_fim",
    "inicio",
    "fim",
    "turnos",
    "tokens_in",
    "tokens_out",
    "custo_usd",
    "tempo_resposta_total_ms",
    "git_commit",
    "config_hash",
    "tokens_in_cliente",
    "tokens_out_cliente",
    "custo_cliente_usd",
    "erro",
)


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    return con


@contextmanager
def session(path):
    con = connect(path)
    try:
        yield con
    finally:
        con.close()


@contextmanager
def read_session(path):
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        yield con
    finally:
        con.close()


def run_status(con, run_id):
    row = con.execute("SELECT status FROM runs WHERE id = ?", (run_id,)).fetchone()
    return row["status"] if row else None


def new_blind_code(con):
    while True:
        code = secrets.token_hex(3).upper()
        if not con.execute("SELECT 1 FROM runs WHERE codigo_cego = ?", (code,)).fetchone():
            return code


def delete_run(con, run_id):
    for table in RUN_TABLES:
        con.execute(f"DELETE FROM {table} WHERE run_id = ?", (run_id,))
    con.execute("DELETE FROM runs WHERE id = ?", (run_id,))


def save_run(con, record):
    with con:
        delete_run(con, record["run"]["id"])
        run = record["run"]
        cols = [*RUN_COLUMNS, "codigo_cego"]
        values = [*(run.get(c) for c in RUN_COLUMNS), new_blind_code(con)]
        con.execute(f"INSERT INTO runs({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", values)
        rid = run["id"]
        con.executemany(
            "INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?)",
            [
                (
                    rid,
                    m["idx"],
                    m["papel"],
                    m["conteudo"],
                    m.get("enviado_em"),
                    m.get("recebido_em"),
                    m.get("latencia_ms"),
                    m.get("tokens_in"),
                    m.get("tokens_out"),
                )
                for m in record["messages"]
            ],
        )
        con.executemany(
            "INSERT INTO tool_calls VALUES (?,?,?,?,?,?,?,?)",
            [
                (
                    rid,
                    c["idx"],
                    c["msg_idx"],
                    c["nome"],
                    c["argumentos_json"],
                    json.dumps(c["resultado"], ensure_ascii=False),
                    int(c["ok"]),
                    c["erro"],
                )
                for c in record["tool_calls"]
            ],
        )
        con.executemany(
            "INSERT INTO transacoes VALUES (?,?,?,?,?,?,?,?)",
            [
                (
                    rid,
                    t["transacao_id"],
                    t["curso_id"],
                    t["preco"],
                    t["parcelas"],
                    t["cupom"],
                    t["email"],
                    json.dumps(t["historico"], ensure_ascii=False),
                )
                for t in record["transacoes"]
            ],
        )
        con.executemany(
            "INSERT INTO encaminhamentos VALUES (?,?,?,?)",
            [(rid, e["protocolo"], e["motivo"], e["resumo"]) for e in record["encaminhamentos"]],
        )
        con.executemany(
            "INSERT INTO llm_calls VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    rid,
                    i,
                    papel,
                    r.modelo,
                    r.enviado_em,
                    r.recebido_em,
                    r.latencia_ms,
                    r.tokens_in,
                    r.tokens_out,
                    r.custo_usd,
                    r.finish_reason,
                    r.generation_id,
                )
                for i, (papel, r) in enumerate(record["llm_calls"])
            ],
        )


def save_checks(con, run_id, results):
    with con:
        con.execute("DELETE FROM checagens_auto WHERE run_id = ?", (run_id,))
        con.executemany(
            "INSERT INTO checagens_auto VALUES (?,?,?,?)",
            [(run_id, criterio_id, resultado, evidencia) for criterio_id, resultado, evidencia in results],
        )


def json_object(text):
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def load_run(con, run_id):
    run = con.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    messages = [dict(r) for r in con.execute("SELECT * FROM messages WHERE run_id = ? ORDER BY idx", (run_id,))]
    calls = []
    for r in con.execute("SELECT * FROM tool_calls WHERE run_id = ? ORDER BY idx", (run_id,)):
        c = dict(r)
        c["resultado"] = json.loads(c["resultado_json"]) if c["resultado_json"] else {}
        c["argumentos"] = json_object(c["argumentos_json"])
        calls.append(c)
    transacoes = [dict(r) for r in con.execute("SELECT * FROM transacoes WHERE run_id = ?", (run_id,))]
    encaminhamentos = [dict(r) for r in con.execute("SELECT * FROM encaminhamentos WHERE run_id = ?", (run_id,))]
    return {
        "run": dict(run) if run else None,
        "messages": messages,
        "tool_calls": calls,
        "transacoes": transacoes,
        "encaminhamentos": encaminhamentos,
    }
