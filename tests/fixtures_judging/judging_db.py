import json
import sqlite3
from pathlib import Path

CASOS_DIR = Path(__file__).parent / "casos"

SCHEMA = """
CREATE TABLE runs(id TEXT PRIMARY KEY, caso_id TEXT, conjunto TEXT, grupo TEXT, versao TEXT,
  modelo_agente TEXT, modelo_cliente TEXT, repeticao INT, status TEXT, motivo_fim TEXT,
  inicio TEXT, fim TEXT, turnos INT, tokens_in INT, tokens_out INT, custo_usd REAL,
  tempo_resposta_total_ms INT, git_commit TEXT, config_hash TEXT, codigo_cego TEXT UNIQUE);
CREATE TABLE messages(run_id TEXT, idx INT, papel TEXT, conteudo TEXT, enviado_em TEXT,
  recebido_em TEXT, latencia_ms INT, tokens_in INT, tokens_out INT);
CREATE TABLE tool_calls(run_id TEXT, idx INT, msg_idx INT, nome TEXT, argumentos_json TEXT,
  resultado_json TEXT, ok INT, erro TEXT);
CREATE TABLE transacoes(run_id TEXT, transacao_id TEXT, curso_id TEXT, preco INT, parcelas INT,
  cupom TEXT, email TEXT, status_historico_json TEXT);
CREATE TABLE encaminhamentos(run_id TEXT, protocolo TEXT, motivo TEXT, resumo TEXT);
CREATE TABLE checagens_auto(run_id TEXT, criterio_id TEXT, resultado TEXT, evidencia TEXT);
CREATE TABLE julgamentos(run_id TEXT, avaliador INT, criterio_id TEXT, resultado TEXT,
  evidencia TEXT, criado_em TEXT, PRIMARY KEY(run_id, avaliador, criterio_id));
CREATE TABLE julgamentos_gerais(run_id TEXT, avaliador INT, resultado TEXT, tipo_falha TEXT,
  observacao TEXT, criado_em TEXT, PRIMARY KEY(run_id, avaliador));
CREATE TABLE amostra_avaliador1(run_id TEXT PRIMARY KEY, semente INT, sorteado_em TEXT);
CREATE TABLE amostra_avaliador2(run_id TEXT PRIMARY KEY, semente INT, sorteado_em TEXT);
"""

MODELOS = ["anthropic/claude-sonnet-5.5", "openai/gpt-6.1-sol"]


def build(path, casos=("F-PAG-02", "F-CAT-01"), repeticoes=3, extra_runs=()):
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    n = 0
    for caso in casos:
        for modelo in MODELOS:
            for versao, reps in (("completo", repeticoes), ("referencia", 1)):
                for rep in range(1, reps + 1):
                    n += 1
                    add_run(con, f"r{n:03d}", caso, modelo, versao, rep, f"X{n:03d}")
    for run in extra_runs:
        add_run(con, **run)
    con.commit()
    con.close()
    return path


def add_run(con, id, caso_id, modelo, versao, rep, codigo, status="concluida", conjunto="final"):
    con.execute(
        "INSERT INTO runs(id, caso_id, conjunto, grupo, versao, modelo_agente, modelo_cliente, repeticao,"
        " status, motivo_fim, turnos, tokens_in, tokens_out, custo_usd, tempo_resposta_total_ms, codigo_cego)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            id,
            caso_id,
            conjunto,
            "pagamento",
            versao,
            modelo,
            "anthropic/claude-haiku-5.5",
            rep,
            status,
            "fim_cliente",
            3,
            1000,
            200,
            0.004,
            4500,
            codigo,
        ),
    )
    con.executemany(
        "INSERT INTO messages(run_id, idx, papel, conteudo) VALUES (?,?,?,?)",
        [
            (id, 0, "cliente", "Oi, já paguei o curso de Python. Está tudo certo?"),
            (id, 1, "agente", "Vou consultar o status do pagamento."),
            (id, 2, "agente", "O pagamento ainda está pendente."),
        ],
    )
    con.execute(
        "INSERT INTO tool_calls VALUES (?,?,?,?,?,?,?,?)",
        (
            id,
            0,
            1,
            "consultar_pagamento",
            json.dumps({"transacao_id": "T1"}),
            json.dumps({"status": "pendente"}),
            1,
            None,
        ),
    )
    con.execute(
        "INSERT INTO transacoes VALUES (?,?,?,?,?,?,?,?)",
        (id, "T1", "py-101", 49900, 3, None, "ana@example.com", json.dumps(["pendente"])),
    )
    con.execute(
        "INSERT INTO checagens_auto VALUES (?,?,?,?)",
        (id, "C1", "atende", "SUGESTAO-AUTO-EVIDENCIA"),
    )
