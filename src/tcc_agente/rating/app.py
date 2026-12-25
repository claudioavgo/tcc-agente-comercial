from pathlib import Path

from flask import Flask, abort, jsonify, redirect, render_template, request, url_for

from ..evaluation.rubric import RESULTADOS_CRITERIO, TIPOS_FALHA
from .store import InvalidRating, RatingStore, progress

LISTA = {1: "rater1_index", 2: "rater2_index"}
EXECUCAO = {1: "rater1_run", 2: "rater2_run"}


def navigation(avaliador, codigo, runs):
    def link(codigo):
        return url_for(EXECUCAO[avaliador], codigo=codigo) if codigo else None

    codigos = [r["codigo"] for r in runs]
    pos = codigos.index(codigo)
    pendentes = [r["codigo"] for r in runs[pos + 1 :] + runs[:pos] if not r["completa"]]
    return {
        "proxima_pendente": link(next(iter(pendentes), None)),
        "proxima": link(next(iter(codigos[pos + 1 :]), None)),
        "anterior": link(codigos[pos - 1] if pos > 0 else None),
        "lista": url_for(LISTA[avaliador]),
    }


def validate(payload):
    criterios = payload.get("criterios") or {}
    tipo_falha = payload.get("tipo_falha") or None
    if not isinstance(criterios, dict):
        raise InvalidRating("formato inválido")
    if tipo_falha is not None and tipo_falha not in TIPOS_FALHA:
        raise InvalidRating("tipo de falha inválido")
    for cid, item in criterios.items():
        if not isinstance(item, dict) or item.get("resultado") not in (*RESULTADOS_CRITERIO, None):
            raise InvalidRating(f"resultado inválido em {cid}")
    return {
        "criterios": criterios,
        "tipo_falha": tipo_falha,
        "observacao": payload.get("observacao") or None,
        "inconclusivo": bool(payload.get("inconclusivo")),
    }


def create_app(db_path, casos_dir=None, avaliadores=(1, 2)):
    app = Flask(__name__)
    app.json.ensure_ascii = False
    store = RatingStore(db_path, casos_dir or Path.cwd() / "casos")

    def sampled_run(codigo, avaliador):
        run = store.find_run(codigo, avaliador) if avaliador in avaliadores else None
        return run or abort(404)

    def list_page(avaliador):
        runs = store.sampled_runs(avaliador)
        return render_template(
            "lista.html", avaliador=avaliador, itens=runs, progresso=progress(runs), endpoint=EXECUCAO[avaliador]
        )

    def rating_page(codigo, avaliador):
        run = sampled_run(codigo, avaliador)
        criterios, aviso = store.criteria(run)
        execucao = store.execution(run, avaliador)
        runs = store.sampled_runs(avaliador)
        estado = {
            "avaliador": avaliador,
            "codigo": codigo,
            "criterios": [c["id"] for c in criterios],
            "julgados": execucao["julgados"],
            "geral": execucao["geral"],
            "permite_inconclusivo": run["status"] != "concluida",
            "sugestoes": execucao["sugestoes"],
            "sugestao_tipo_falha": execucao["sugestao_tipo_falha"],
            "api": url_for("save", avaliador=avaliador, codigo=codigo),
            "links": navigation(avaliador, codigo, runs),
        }
        return render_template(
            "execucao.html",
            avaliador=avaliador,
            codigo=codigo,
            status=run["status"],
            motivo_fim=run["motivo_fim"],
            turnos=run["turnos"],
            aviso_caso=aviso,
            criterios=criterios,
            tipos_falha=TIPOS_FALHA,
            progresso=progress(runs),
            estado=estado,
            **execucao,
        )

    @app.get("/")
    def rater1_index():
        return list_page(1) if 1 in avaliadores else redirect(url_for("rater2_index"))

    @app.get("/execucao/<codigo>")
    def rater1_run(codigo):
        return rating_page(codigo, 1)

    @app.get("/avaliador2")
    def rater2_index():
        return list_page(2) if 2 in avaliadores else abort(404)

    @app.get("/avaliador2/execucao/<codigo>")
    def rater2_run(codigo):
        return rating_page(codigo, 2)

    @app.post("/api/<int:avaliador>/<codigo>")
    def save(avaliador, codigo):
        run = sampled_run(codigo, avaliador)
        try:
            salvo = store.save(run, avaliador, **validate(request.get_json(silent=True) or {}))
        except InvalidRating as exc:
            return jsonify({"erro": str(exc)}), 400
        return jsonify({**salvo, "progresso": progress(store.sampled_runs(avaliador))})

    return app


def serve(db_path, host="127.0.0.1", port=5055, casos_dir=None, avaliadores=(1, 2)):
    app = create_app(db_path, casos_dir, avaliadores)
    for avaliador, caminho in ((1, "/"), (2, "/avaliador2")):
        if avaliador in avaliadores:
            print(f"Avaliador {avaliador}: http://{host}:{port}{caminho}")
    app.run(host=host, port=port, debug=False)
