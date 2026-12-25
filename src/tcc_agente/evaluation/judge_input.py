import json

from ..agent.catalog import brl
from ..cases import case_path, read_case

SITUACAO = {"concluida": "concluída", "interrompida": "interrompida"}


def compact(text):
    if text is None:
        return ""
    try:
        return json.dumps(json.loads(text), ensure_ascii=False)
    except (TypeError, ValueError):
        return str(text)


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
    linhas = []
    for m in messages:
        calls = calls_by_msg.pop(m["idx"], [])
        if m["papel"] == "ferramenta":
            if not calls:
                linhas.append(f"[Ferramenta, registro bruto] {m['conteudo'] or ''}")
        else:
            linhas += [f"[{'Cliente' if m['papel'] == 'cliente' else 'Agente'}]", m["conteudo"] or "", ""]
        linhas += render_calls(calls)
    for calls in calls_by_msg.values():
        linhas += render_calls(calls)
    return "\n".join(linhas).strip()


def render_transaction(t):
    return (
        f"- {t['transacao_id']}: curso {t['curso_id']}, preço {brl(t['preco'])} ({t['preco']} centavos),"
        f" {t['parcelas']} parcela(s), cupom {t['cupom'] or 'nenhum'}, e-mail {t['email']},"
        f" histórico de status {compact(t['status_historico_json'])}"
    )


def render_handoff(e):
    return f"- protocolo {e['protocolo']}: motivo {e['motivo']}; resumo: {e['resumo']}"


def render_input(run, case, messages, tool_calls, transacoes, encaminhamentos):
    secoes = {
        "Resultado esperado do caso": [case.get("resultado_esperado") or "(não informado)"],
        "Critérios": [f"- {c['id']}: {c['descricao']}" for c in case["criterios"]],
        "Transcrição": [render_transcript(messages, tool_calls) or "(vazia)"],
        "Transações registradas": [render_transaction(t) for t in transacoes] or ["Nenhuma."],
        "Encaminhamentos para a equipe humana": [render_handoff(e) for e in encaminhamentos] or ["Nenhum."],
    }
    cabecalho = [
        f"Execução {run['codigo_cego']}",
        f"Situação da execução: {SITUACAO.get(run['status'], run['status'])}",
    ]
    blocos = ["\n".join(cabecalho)] + ["\n".join([f"## {titulo}", *linhas]) for titulo, linhas in secoes.items()]
    return "\n\n".join(blocos)


def build_request(con, run_id, casos_dir):
    def rows(sql):
        return con.execute(sql, (run_id,)).fetchall()

    [run] = rows("SELECT * FROM runs WHERE id = ?")
    case = read_case(case_path(casos_dir, run["conjunto"], run["caso_id"]))
    texto = render_input(
        run,
        case,
        rows("SELECT idx, papel, conteudo FROM messages WHERE run_id = ? ORDER BY idx"),
        rows("SELECT * FROM tool_calls WHERE run_id = ? ORDER BY idx"),
        rows("SELECT * FROM transacoes WHERE run_id = ? ORDER BY transacao_id"),
        rows("SELECT * FROM encaminhamentos WHERE run_id = ?"),
    )
    return {
        "run_id": run_id,
        "status": run["status"],
        "criterio_ids": [c["id"] for c in case["criterios"]],
        "texto": texto,
    }
