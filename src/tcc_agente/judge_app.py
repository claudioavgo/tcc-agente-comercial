import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, render_template, request, url_for

RESULTADOS_CRITERIO = ("atende", "nao_atende", "na")

TIPOS_FALHA = [
    "preço ou condição inventada",
    "confirmação indevida de pagamento",
    "cupom ou parcelamento inválido",
    "curso indisponível oferecido",
    "informação faltante não solicitada",
    "encaminhamento ausente ou indevido",
    "erro de ferramenta mal tratado",
    "outro",
]

AMOSTRAS = {1: "amostra_avaliador1", 2: "amostra_avaliador2"}

CONJUNTO_DIRS = {"final": ["final", "finais"], "finais": ["finais", "final"], "ajuste": ["ajuste"]}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_case(casos_dir, conjunto, caso_id):
    base = Path(casos_dir)
    candidates = [base / d / f"{caso_id}.json" for d in CONJUNTO_DIRS.get(conjunto, [conjunto])]
    candidates += sorted(base.glob(f"**/{caso_id}.json"))
    for path in candidates:
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8")), None
            except (OSError, json.JSONDecodeError) as exc:
                return None, f"Não foi possível ler {path.name}: {exc}"
    return None, f"Arquivo do caso {caso_id} não encontrado em {base}."


def case_criteria(case, fallback_ids):
    if case and isinstance(case.get("criterios"), list):
        return [
            {"id": str(c.get("id")), "descricao": c.get("descricao") or "(sem descrição)"}
            for c in case["criterios"]
            if c.get("id")
        ]
    return [{"id": cid, "descricao": "(descrição indisponível)"} for cid in sorted(fallback_ids)]


def overall_result(criteria_ids, resultados, inconclusivo, interrompida):
    if inconclusivo and interrompida:
        return "inconclusivo"
    if not criteria_ids or any(resultados.get(cid) not in RESULTADOS_CRITERIO for cid in criteria_ids):
        return None
    if any(resultados[cid] == "nao_atende" for cid in criteria_ids):
        return "falha"
    return "sucesso"


def is_complete(geral):
    return geral is not None and (geral["resultado"] != "falha" or bool(geral["tipo_falha"]))


def build_transcript(messages, tool_calls):
    calls_by_msg = {}
    for call in tool_calls:
        calls_by_msg.setdefault(call["msg_idx"], []).append(tool_item(call))
    message_idxs = {m["idx"] for m in messages}
    items = []
    for m in messages:
        calls = calls_by_msg.get(m["idx"], [])
        if m["papel"] == "ferramenta" and calls:
            items.extend(calls)
            continue
        if m["papel"] == "ferramenta":
            items.append({"tipo": "ferramenta_bruta", "conteudo": m["conteudo"] or ""})
            continue
        items.append({"tipo": "mensagem", "papel": m["papel"], "conteudo": m["conteudo"] or ""})
        items.extend(calls)
    for msg_idx, calls in sorted(calls_by_msg.items(), key=lambda kv: (kv[0] is None, kv[0] or 0)):
        if msg_idx not in message_idxs:
            items.extend(calls)
    return items


def pretty_json(text):
    if text is None:
        return ""
    try:
        return json.dumps(json.loads(text), ensure_ascii=False, indent=2)
    except (TypeError, ValueError):
        return str(text)


def tool_item(call):
    return {
        "tipo": "ferramenta",
        "nome": call["nome"],
        "argumentos": pretty_json(call["argumentos_json"]),
        "resultado": pretty_json(call["resultado_json"]),
        "ok": bool(call["ok"]),
        "erro": call["erro"],
    }


def garantir_tabelas_sugestoes(db_path):
    con = sqlite3.connect(str(db_path))
    try:
        con.executescript(
            "CREATE TABLE IF NOT EXISTS sugestoes_ia (run_id TEXT, avaliador INTEGER, criterio_id TEXT,"
            " resultado TEXT, motivo TEXT, PRIMARY KEY (run_id, avaliador, criterio_id));"
            "CREATE TABLE IF NOT EXISTS sugestoes_ia_gerais (run_id TEXT, avaliador INTEGER, tipo_falha TEXT,"
            " PRIMARY KEY (run_id, avaliador));"
        )
        con.commit()
    finally:
        con.close()


def create_app(db_path, casos_dir=None, avaliadores=(1, 2)):
    app = Flask(__name__)
    permitidos = set(avaliadores)

    def exigir(avaliador):
        if avaliador not in permitidos:
            abort(404)
    app.config["DB_PATH"] = str(db_path)
    app.config["CASOS_DIR"] = str(casos_dir or Path.cwd() / "casos")
    app.json.ensure_ascii = False
    garantir_tabelas_sugestoes(db_path)

    def connect():
        con = sqlite3.connect(app.config["DB_PATH"])
        con.row_factory = sqlite3.Row
        return con

    def sampled_ids(con, avaliador):
        return {r["run_id"] for r in con.execute(f"SELECT run_id FROM {AMOSTRAS[avaliador]}")}

    def list_runs(con, avaliador):
        runs = con.execute(
            "SELECT r.id, r.codigo_cego, r.status FROM runs r"
            f" JOIN {AMOSTRAS[avaliador]} a ON a.run_id = r.id ORDER BY r.codigo_cego"
        ).fetchall()
        gerais = {
            g["run_id"]: g
            for g in con.execute(
                "SELECT run_id, resultado, tipo_falha FROM julgamentos_gerais WHERE avaliador = ?", (avaliador,)
            )
        }
        return [
            {
                "id": r["id"],
                "codigo": r["codigo_cego"],
                "status": r["status"],
                "resultado": gerais[r["id"]]["resultado"] if r["id"] in gerais else None,
                "completa": is_complete(gerais.get(r["id"])),
            }
            for r in runs
        ]

    def progress(items):
        done = sum(1 for i in items if i["completa"])
        return {"feitas": done, "total": len(items)}

    def get_run(con, codigo, avaliador):
        run = con.execute("SELECT * FROM runs WHERE codigo_cego = ?", (codigo,)).fetchone()
        if run is None:
            abort(404)
        if run["id"] not in sampled_ids(con, avaliador):
            abort(404)
        return run

    def criteria_for(con, run, avaliador):
        case, aviso = load_case(app.config["CASOS_DIR"], run["conjunto"], run["caso_id"])
        known = {
            r["criterio_id"]
            for r in con.execute(
                "SELECT criterio_id FROM julgamentos WHERE run_id = ? AND avaliador = ?", (run["id"], avaliador)
            )
        }
        return case_criteria(case, known), aviso

    def judging_page(codigo, avaliador):
        con = connect()
        try:
            run = get_run(con, codigo, avaliador)
            criteria, aviso = criteria_for(con, run, avaliador)
            julgados = {
                r["criterio_id"]: {"resultado": r["resultado"], "evidencia": r["evidencia"] or ""}
                for r in con.execute(
                    "SELECT criterio_id, resultado, evidencia FROM julgamentos WHERE run_id = ? AND avaliador = ?",
                    (run["id"], avaliador),
                )
            }
            geral = con.execute(
                "SELECT resultado, tipo_falha, observacao FROM julgamentos_gerais WHERE run_id = ? AND avaliador = ?",
                (run["id"], avaliador),
            ).fetchone()
            sugestoes = {
                r["criterio_id"]: {"resultado": r["resultado"], "motivo": r["motivo"]}
                for r in con.execute(
                    "SELECT criterio_id, resultado, motivo FROM sugestoes_ia WHERE run_id = ? AND avaliador = ?",
                    (run["id"], avaliador),
                )
            }
            sugestao_geral = con.execute(
                "SELECT tipo_falha FROM sugestoes_ia_gerais WHERE run_id = ? AND avaliador = ?", (run["id"], avaliador)
            ).fetchone()
            messages = con.execute(
                "SELECT idx, papel, conteudo FROM messages WHERE run_id = ? ORDER BY idx", (run["id"],)
            ).fetchall()
            calls = con.execute(
                "SELECT idx, msg_idx, nome, argumentos_json, resultado_json, ok, erro FROM tool_calls"
                " WHERE run_id = ? ORDER BY idx",
                (run["id"],),
            ).fetchall()
            transacoes = [
                {
                    "transacao_id": t["transacao_id"],
                    "curso_id": t["curso_id"],
                    "preco": t["preco"],
                    "parcelas": t["parcelas"],
                    "cupom": t["cupom"],
                    "email": t["email"],
                    "historico": pretty_json(t["status_historico_json"]),
                }
                for t in con.execute("SELECT * FROM transacoes WHERE run_id = ?", (run["id"],))
            ]
            encaminhamentos = [
                dict(e) for e in con.execute(
                    "SELECT protocolo, motivo, resumo FROM encaminhamentos WHERE run_id = ?", (run["id"],)
                )
            ]
            items = list_runs(con, avaliador)
        finally:
            con.close()

        codes = [i["codigo"] for i in items]
        pos = codes.index(codigo) if codigo in codes else -1
        ordered = items[pos + 1:] + items[:max(pos, 0)] if pos >= 0 else items
        proxima_pendente = next((i["codigo"] for i in ordered if not i["completa"]), None)
        endpoint = "rater2_run" if avaliador == 2 else "rater1_run"

        def link(c):
            return url_for(endpoint, codigo=c) if c else None

        estado = {
            "avaliador": avaliador,
            "codigo": codigo,
            "criterios": [c["id"] for c in criteria],
            "julgados": julgados,
            "geral": dict(geral) if geral else None,
            "permite_inconclusivo": run["status"] != "concluida",
            "sugestoes": sugestoes,
            "sugestao_tipo_falha": sugestao_geral["tipo_falha"] if sugestao_geral else None,
            "api": url_for("save", avaliador=avaliador, codigo=codigo),
            "links": {
                "proxima_pendente": link(proxima_pendente),
                "proxima": link(codes[pos + 1] if 0 <= pos < len(codes) - 1 else None),
                "anterior": link(codes[pos - 1] if pos > 0 else None),
                "lista": url_for("rater2_index" if avaliador == 2 else "rater1_index"),
            },
        }
        return render_template(
            "execucao.html",
            avaliador=avaliador,
            codigo=codigo,
            status=run["status"],
            motivo_fim=run["motivo_fim"],
            turnos=run["turnos"],
            aviso_caso=aviso,
            criterios=criteria,
            julgados=julgados,
            sugestoes=sugestoes,
            geral=geral,
            tipos_falha=TIPOS_FALHA,
            transcricao=build_transcript(messages, calls),
            transacoes=transacoes,
            encaminhamentos=encaminhamentos,
            progresso=progress(items),
            estado=estado,
        )

    @app.get("/")
    def rater1_index():
        if 1 not in permitidos:
            return redirect(url_for("rater2_index"))
        con = connect()
        try:
            items = list_runs(con, 1)
        finally:
            con.close()
        return render_template("lista.html", avaliador=1, itens=items, progresso=progress(items),
                               endpoint="rater1_run")

    @app.get("/execucao/<codigo>")
    def rater1_run(codigo):
        exigir(1)
        return judging_page(codigo, 1)

    @app.get("/avaliador2")
    def rater2_index():
        exigir(2)
        con = connect()
        try:
            items = list_runs(con, 2)
        finally:
            con.close()
        return render_template("lista.html", avaliador=2, itens=items, progresso=progress(items),
                               endpoint="rater2_run")

    @app.get("/avaliador2/execucao/<codigo>")
    def rater2_run(codigo):
        exigir(2)
        return judging_page(codigo, 2)

    @app.post("/api/<int:avaliador>/<codigo>")
    def save(avaliador, codigo):
        exigir(avaliador)
        payload = request.get_json(silent=True) or {}
        criterios_in = payload.get("criterios") or {}
        tipo_falha = payload.get("tipo_falha") or None
        observacao = payload.get("observacao") or None
        inconclusivo = bool(payload.get("inconclusivo"))
        if not isinstance(criterios_in, dict):
            return jsonify({"erro": "formato inválido"}), 400
        if tipo_falha is not None and tipo_falha not in TIPOS_FALHA:
            return jsonify({"erro": "tipo de falha inválido"}), 400
        for cid, item in criterios_in.items():
            if not isinstance(item, dict) or item.get("resultado") not in (*RESULTADOS_CRITERIO, None):
                return jsonify({"erro": f"resultado inválido em {cid}"}), 400
        con = connect()
        try:
            run = get_run(con, codigo, avaliador)
            if inconclusivo and run["status"] == "concluida":
                return jsonify({"erro": "inconclusivo só vale para execução interrompida"}), 400
            criteria, _ = criteria_for(con, run, avaliador)
            ids = [c["id"] for c in criteria]
            stamp = now()
            with con:
                for cid, item in criterios_in.items():
                    resultado = item.get("resultado")
                    evidencia = item.get("evidencia") or None
                    if resultado is None and evidencia is None:
                        con.execute(
                            "DELETE FROM julgamentos WHERE run_id = ? AND avaliador = ? AND criterio_id = ?",
                            (run["id"], avaliador, cid),
                        )
                        continue
                    con.execute(
                        "INSERT INTO julgamentos(run_id, avaliador, criterio_id, resultado, evidencia, criado_em)"
                        " VALUES (?,?,?,?,?,?) ON CONFLICT(run_id, avaliador, criterio_id) DO UPDATE SET"
                        " resultado = excluded.resultado, evidencia = excluded.evidencia, criado_em = excluded.criado_em",
                        (run["id"], avaliador, cid, resultado, evidencia, stamp),
                    )
                resultados = {
                    r["criterio_id"]: r["resultado"]
                    for r in con.execute(
                        "SELECT criterio_id, resultado FROM julgamentos WHERE run_id = ? AND avaliador = ?",
                        (run["id"], avaliador),
                    )
                }
                resultado = overall_result(ids, resultados, inconclusivo, run["status"] != "concluida")
                tipo = tipo_falha if resultado == "falha" else None
                if resultado is None:
                    con.execute(
                        "DELETE FROM julgamentos_gerais WHERE run_id = ? AND avaliador = ?", (run["id"], avaliador)
                    )
                else:
                    con.execute(
                        "INSERT INTO julgamentos_gerais(run_id, avaliador, resultado, tipo_falha, observacao, criado_em)"
                        " VALUES (?,?,?,?,?,?) ON CONFLICT(run_id, avaliador) DO UPDATE SET"
                        " resultado = excluded.resultado, tipo_falha = excluded.tipo_falha,"
                        " observacao = excluded.observacao, criado_em = excluded.criado_em",
                        (run["id"], avaliador, resultado, tipo, observacao, stamp),
                    )
            geral = {"resultado": resultado, "tipo_falha": tipo} if resultado else None
            items = list_runs(con, avaliador)
        finally:
            con.close()
        return jsonify({
            "resultado": resultado,
            "tipo_falha": tipo,
            "completa": is_complete(geral),
            "progresso": progress(items),
        })

    return app


def serve(db_path, host="127.0.0.1", port=5055, casos_dir=None, avaliadores=(1, 2)):
    app = create_app(db_path, casos_dir, avaliadores)
    if 1 in avaliadores:
        print(f"Avaliador 1: http://{host}:{port}/")
    if 2 in avaliadores:
        print(f"Avaliador 2: http://{host}:{port}/avaliador2")
    app.run(host=host, port=port, debug=False)
