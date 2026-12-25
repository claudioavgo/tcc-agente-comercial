import json
import sqlite3
from contextlib import closing
from pathlib import Path

from ..cases import case_path, read_case
from ..clock import now_iso
from ..evaluation.rubric import overall_result
from ..evaluation.sample import AMOSTRAS

TABELAS_SUGESTOES = """
CREATE TABLE IF NOT EXISTS sugestoes_ia(
  run_id TEXT, avaliador INTEGER, criterio_id TEXT, resultado TEXT, motivo TEXT,
  PRIMARY KEY (run_id, avaliador, criterio_id));
CREATE TABLE IF NOT EXISTS sugestoes_ia_gerais(
  run_id TEXT, avaliador INTEGER, tipo_falha TEXT, PRIMARY KEY (run_id, avaliador));
"""


class InvalidRating(ValueError):
    pass


def is_complete(geral):
    return geral is not None and (geral["resultado"] != "falha" or bool(geral["tipo_falha"]))


def progress(runs):
    return {"feitas": sum(r["completa"] for r in runs), "total": len(runs)}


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


def build_transcript(messages, tool_calls):
    calls_by_msg = {}
    for call in tool_calls:
        calls_by_msg.setdefault(call["msg_idx"], []).append(tool_item(call))
    items = []
    for m in messages:
        calls = calls_by_msg.pop(m["idx"], [])
        conteudo = m["conteudo"] or ""
        if m["papel"] != "ferramenta":
            items.append({"tipo": "mensagem", "papel": m["papel"], "conteudo": conteudo})
        elif not calls:
            items.append({"tipo": "ferramenta_bruta", "conteudo": conteudo})
        items += calls
    for calls in calls_by_msg.values():
        items += calls
    return items


class RatingStore:
    def __init__(self, db_path, casos_dir):
        self.db_path = str(db_path)
        self.casos_dir = Path(casos_dir)
        with self.session() as con:
            con.executescript(TABELAS_SUGESTOES)

    def session(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        return closing(con)

    def sampled_runs(self, avaliador):
        with self.session() as con:
            rows = con.execute(
                "SELECT r.id, r.codigo_cego AS codigo, r.status, g.resultado, g.tipo_falha FROM runs r"
                f" JOIN {AMOSTRAS[avaliador]} a ON a.run_id = r.id"
                " LEFT JOIN julgamentos_gerais g ON g.run_id = r.id AND g.avaliador = ?"
                " ORDER BY r.codigo_cego",
                (avaliador,),
            ).fetchall()
        return [{**row, "completa": bool(row["resultado"]) and is_complete(row)} for row in map(dict, rows)]

    def find_run(self, codigo, avaliador):
        with self.session() as con:
            return con.execute(
                f"SELECT r.* FROM runs r JOIN {AMOSTRAS[avaliador]} a ON a.run_id = r.id WHERE r.codigo_cego = ?",
                (codigo,),
            ).fetchone()

    def criteria(self, run):
        path = case_path(self.casos_dir, run["conjunto"], run["caso_id"])
        try:
            return read_case(path)["criterios"], None
        except FileNotFoundError:
            return [], f"Arquivo do caso {run['caso_id']} não encontrado em {self.casos_dir}."
        except (OSError, ValueError) as exc:
            return [], f"Não foi possível ler {path.name}: {exc}"

    def execution(self, run, avaliador):
        with self.session() as con:

            def rows(sql, *args):
                return con.execute(sql, (run["id"], *args)).fetchall()

            def first(sql, *args):
                return next(iter(rows(sql, *args)), None)

            geral = first(
                "SELECT resultado, tipo_falha, observacao FROM julgamentos_gerais WHERE run_id = ? AND avaliador = ?",
                avaliador,
            )
            sugestao_geral = first(
                "SELECT tipo_falha FROM sugestoes_ia_gerais WHERE run_id = ? AND avaliador = ?", avaliador
            )
            return {
                "julgados": {
                    r["criterio_id"]: {"resultado": r["resultado"], "evidencia": r["evidencia"] or ""}
                    for r in rows("SELECT * FROM julgamentos WHERE run_id = ? AND avaliador = ?", avaliador)
                },
                "geral": dict(geral) if geral else None,
                "sugestoes": {
                    r["criterio_id"]: {"resultado": r["resultado"], "motivo": r["motivo"]}
                    for r in rows("SELECT * FROM sugestoes_ia WHERE run_id = ? AND avaliador = ?", avaliador)
                },
                "sugestao_tipo_falha": sugestao_geral["tipo_falha"] if sugestao_geral else None,
                "transcricao": build_transcript(
                    rows("SELECT * FROM messages WHERE run_id = ? ORDER BY idx"),
                    rows("SELECT * FROM tool_calls WHERE run_id = ? ORDER BY idx"),
                ),
                "transacoes": [
                    {**dict(t), "historico": pretty_json(t["status_historico_json"])}
                    for t in rows("SELECT * FROM transacoes WHERE run_id = ?")
                ],
                "encaminhamentos": rows("SELECT * FROM encaminhamentos WHERE run_id = ?"),
            }

    def save(self, run, avaliador, criterios, tipo_falha=None, observacao=None, inconclusivo=False):
        interrompida = run["status"] != "concluida"
        if inconclusivo and not interrompida:
            raise InvalidRating("inconclusivo só vale para execução interrompida")
        ids = [c["id"] for c in self.criteria(run)[0]]
        chave = (run["id"], avaliador)
        with self.session() as con, con:
            for cid, item in criterios.items():
                self.save_criterion(con, chave, cid, item.get("resultado"), item.get("evidencia") or None)
            resultados = dict(
                con.execute("SELECT criterio_id, resultado FROM julgamentos WHERE run_id = ? AND avaliador = ?", chave)
            )
            resultado = overall_result(ids, resultados, inconclusivo, interrompida)
            geral = {"resultado": resultado, "tipo_falha": tipo_falha if resultado == "falha" else None}
            self.save_overall(con, chave, geral, observacao)
        return {**geral, "completa": resultado is not None and is_complete(geral)}

    @staticmethod
    def save_criterion(con, chave, criterio_id, resultado, evidencia):
        if resultado is None and evidencia is None:
            con.execute(
                "DELETE FROM julgamentos WHERE run_id = ? AND avaliador = ? AND criterio_id = ?", (*chave, criterio_id)
            )
            return
        con.execute(
            "INSERT INTO julgamentos(run_id, avaliador, criterio_id, resultado, evidencia, criado_em)"
            " VALUES (?,?,?,?,?,?) ON CONFLICT(run_id, avaliador, criterio_id) DO UPDATE SET"
            " resultado = excluded.resultado, evidencia = excluded.evidencia, criado_em = excluded.criado_em",
            (*chave, criterio_id, resultado, evidencia, now_iso()),
        )

    @staticmethod
    def save_overall(con, chave, geral, observacao):
        if geral["resultado"] is None:
            con.execute("DELETE FROM julgamentos_gerais WHERE run_id = ? AND avaliador = ?", chave)
            return
        con.execute(
            "INSERT INTO julgamentos_gerais(run_id, avaliador, resultado, tipo_falha, observacao, criado_em)"
            " VALUES (?,?,?,?,?,?) ON CONFLICT(run_id, avaliador) DO UPDATE SET"
            " resultado = excluded.resultado, tipo_falha = excluded.tipo_falha,"
            " observacao = excluded.observacao, criado_em = excluded.criado_em",
            (*chave, geral["resultado"], geral["tipo_falha"], observacao, now_iso()),
        )
