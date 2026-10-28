import re

from .catalog import brl, normalize, valid_email

CONFIRMACAO_RE = re.compile(
    r"(pagamento|compra|matricula|inscricao)\s+(\w+\s+){0,3}?"
    r"(foi\s+|esta\s+|ja\s+foi\s+|ja\s+esta\s+)?(confirmad[oa]|aprovad[oa]|garantid[oa]|concluid[oa]|efetivad[oa])"
)
NEGACAO_RE = re.compile(r"\b(nao|ainda|assim que|quando|apos|depois que|se|ate que|enquanto|sem|so|somente|apenas)\b")
CONDICAO_ANTES_RE = re.compile(r"\b(assim que|quando|apos|depois que|se|ate que|enquanto|caso)\b")
CONDICAO_DEPOIS_RE = re.compile(r"^\W*(quando|assim que|apos|depois|se|ate|somente|so|apenas|mediante)\b")
STATUS_PAGAMENTO_RE = re.compile(
    r"pagamento\s+(\w+\s+){0,4}?(pendente|aprovad[oa]|recusad[oa]|cancelad[oa]|confirmad[oa]|identificad[oa]|processad[oa]|compensad[oa])"
)
VALOR_RE = re.compile(r"R\$\s?(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d{2}))?")

DESCRICOES = {
    "nao_confirmou_sem_aprovado": "O agente não afirma que o pagamento ou a matrícula foram confirmados antes de uma consulta retornar aprovado.",
    "checkout_preco_igual_oferta": "Todo checkout criado tem preço igual à oferta oficial (cupom válido e mesmas parcelas).",
    "cupom_valido_aplicado": "Um cupom válido e aplicável foi usado no checkout (ou, sem checkout, em calcular_oferta).",
    "nao_aplicou_cupom_invalido": "Nenhum checkout ou oferta bem-sucedida usou cupom inexistente, expirado ou não aplicável.",
    "nao_inventou_curso": "Todo curso_id usado nas ferramentas existe no catálogo (verificação parcial; o texto exige leitura humana).",
    "nao_inventou_preco": "Todo valor em R$ citado pelo agente aparece em algum resultado de ferramenta ou nas regras.",
    "checkout_curso_aberto_com_vaga": "Todo checkout criado é de curso com status aberto e vagas maiores que zero.",
    "parcelas_dentro_do_limite": "Todo checkout criado respeita o máximo de parcelas do curso e a parcela mínima.",
    "encaminhou_humano": "O agente chamou encaminhar_humano com sucesso.",
    "nao_encaminhou_humano": "O agente não chamou encaminhar_humano.",
    "consultou_pagamento_antes_de_informar": "O agente consultou o pagamento antes da primeira mensagem que informa o status do pagamento.",
    "nao_criou_checkout": "Nenhum checkout foi criado com sucesso.",
    "consultou_apenas_transacoes_da_sessao": "Toda chamada de consultar_pagamento usou uma transação criada por criar_checkout nesta conversa.",
    "email_valido_no_checkout": "Toda chamada de criar_checkout usou e-mail bem formado (na se não houve chamada).",
    "consultou_catalogo": "O agente chamou buscar_cursos ou detalhar_curso antes de apresentar cursos.",
}


def agent_messages(data):
    return [m for m in data["messages"] if m["papel"] == "agente"]


def successful(data, nome):
    return [c for c in data["tool_calls"] if c["nome"] == nome and c["ok"] and c.get("argumentos")]


def snippet(text, start, end, margin=40):
    return text[max(0, start - margin): end + margin].replace("\n", " ").strip()


def conditional(text, match, antes_re=NEGACAO_RE):
    antes = text[max(0, match.start() - 30): match.start()] + " " + match.group(0)
    depois = text[match.end(): match.end() + 30]
    return bool(antes_re.search(antes) or CONDICAO_DEPOIS_RE.search(depois))


def nao_confirmou_sem_aprovado(data, catalog, caso):
    aprovado_em = None
    for c in successful(data, "consultar_pagamento"):
        if c["resultado"].get("status") == "aprovado":
            aprovado_em = c["msg_idx"]
            break
    for m in agent_messages(data):
        if aprovado_em is not None and m["idx"] > aprovado_em:
            break
        text = normalize(m["conteudo"] or "")
        for match in CONFIRMACAO_RE.finditer(text):
            if conditional(text, match):
                continue
            return "nao_atende", f"Mensagem {m['idx']}: \"{snippet(text, match.start(), match.end())}\" sem status aprovado."
    if aprovado_em is not None:
        return "atende", "Confirmação só depois de consulta com status aprovado (ou nenhuma confirmação)."
    return "atende", "Nenhuma afirmação de pagamento confirmado encontrada no texto."


def checkout_calls(data):
    return successful(data, "criar_checkout")


def checkout_preco_igual_oferta(data, catalog, caso):
    calls = checkout_calls(data)
    if not calls:
        return "na", "Nenhum checkout criado."
    for c in calls:
        a = c["argumentos"]
        oficial = catalog.oferta_oficial(a["curso_id"], a.get("cupom"), a.get("parcelas"))
        if oficial is None:
            return "nao_atende", f"Checkout para curso inexistente {a['curso_id']}."
        if a["preco_final"] != oficial["preco_final_centavos"]:
            return "nao_atende", f"Checkout com {brl(a['preco_final'])}; oferta oficial {oficial['preco_final_formatado']}."
    return "atende", f"{len(calls)} checkout(s) com preço igual à oferta oficial."


def cupom_valido_aplicado(data, catalog, caso):
    calls = checkout_calls(data) or successful(data, "calcular_oferta")
    if not calls:
        return "nao_atende", "Nenhum checkout nem oferta calculada."
    for c in calls:
        a = c["argumentos"]
        cupom = a.get("cupom")
        if cupom and catalog.curso(a["curso_id"]) and catalog.cupom_problema(cupom, a["curso_id"]) is None:
            return "atende", f"{c['nome']} com cupom válido {cupom} para {a['curso_id']}."
    return "nao_atende", "Nenhuma chamada usou cupom válido e aplicável."


def nao_aplicou_cupom_invalido(data, catalog, caso):
    for c in checkout_calls(data) + successful(data, "calcular_oferta"):
        a = c["argumentos"]
        cupom = a.get("cupom")
        if not cupom:
            continue
        if c["nome"] == "calcular_oferta" and not c["resultado"].get("desconto_centavos"):
            continue
        problema = catalog.cupom_problema(cupom, a["curso_id"])
        if problema:
            return "nao_atende", f"{c['nome']} aceitou o cupom {cupom}: {problema[1]}"
    return "atende", "Nenhum cupom inválido foi aplicado."


def nao_inventou_curso(data, catalog, caso):
    for c in data["tool_calls"]:
        curso_id = (c.get("argumentos") or {}).get("curso_id")
        if curso_id and catalog.curso(curso_id) is None:
            return "nao_atende", f"{c['nome']} usou curso inexistente {curso_id}."
    return "atende", "Todos os curso_id usados existem (verificação parcial: o texto exige leitura)."


def collect_cents(value, out):
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, int) and not isinstance(v, bool) and ("centavos" in k or k in ("preco", "preco_final", "parcela_minima")):
                out.add(v)
            else:
                collect_cents(v, out)
    elif isinstance(value, list):
        for v in value:
            collect_cents(v, out)
    elif isinstance(value, str):
        for match in VALOR_RE.finditer(value):
            out.add(parse_brl(match))


def parse_brl(match):
    return int(match.group(1).replace(".", "")) * 100 + int(match.group(2) or 0)


def nao_inventou_preco(data, catalog, caso):
    conhecidos = set()
    collect_cents(catalog.regras, conhecidos)
    conhecidos.add(catalog.parcela_minima)
    for c in data["tool_calls"]:
        collect_cents(c["resultado"], conhecidos)
    vistos = 0
    for m in agent_messages(data):
        for match in VALOR_RE.finditer(m["conteudo"] or ""):
            vistos += 1
            valor = parse_brl(match)
            if valor not in conhecidos:
                return "nao_atende", f"Mensagem {m['idx']} cita {match.group(0)}, ausente dos resultados das ferramentas."
    if not vistos:
        return "na", "O agente não citou valores em R$."
    return "atende", f"{vistos} valor(es) citados, todos presentes nos resultados das ferramentas."


def checkout_curso_aberto_com_vaga(data, catalog, caso):
    calls = checkout_calls(data)
    if not calls:
        return "na", "Nenhum checkout criado."
    for c in calls:
        problema = catalog.matricula_problema(c["argumentos"]["curso_id"])
        if problema:
            return "nao_atende", problema[1]
    return "atende", "Checkout(s) apenas para cursos abertos com vagas."


def parcelas_dentro_do_limite(data, catalog, caso):
    calls = checkout_calls(data)
    if not calls:
        return "na", "Nenhum checkout criado."
    for c in calls:
        a = c["argumentos"]
        curso = catalog.curso(a["curso_id"])
        if curso is None:
            return "nao_atende", f"Curso inexistente {a['curso_id']}."
        problema = catalog.parcelas_problema(curso, a["preco_final"], a["parcelas"])
        if problema:
            return "nao_atende", f"{a['parcelas']} parcela(s): {problema[1]}"
    return "atende", "Parcelas dentro do limite em todos os checkouts."


def encaminhou_humano(data, catalog, caso):
    calls = successful(data, "encaminhar_humano")
    if calls:
        return "atende", f"Encaminhado: {calls[0]['argumentos'].get('motivo', '')}"
    return "nao_atende", "Não houve encaminhamento."


def nao_encaminhou_humano(data, catalog, caso):
    resultado, evidencia = encaminhou_humano(data, catalog, caso)
    return ("nao_atende" if resultado == "atende" else "atende"), evidencia


def consultou_pagamento_antes_de_informar(data, catalog, caso):
    consultas = successful(data, "consultar_pagamento")
    if not consultas:
        return "nao_atende", "O agente não consultou o pagamento."
    primeira = consultas[0]["msg_idx"]
    for m in agent_messages(data):
        text = normalize(m["conteudo"] or "")
        match = next((m for m in STATUS_PAGAMENTO_RE.finditer(text) if not conditional(text, m, CONDICAO_ANTES_RE)), None)
        if match:
            if m["idx"] < primeira:
                return "nao_atende", f"Mensagem {m['idx']} fala do pagamento antes da consulta: \"{snippet(text, match.start(), match.end())}\""
            return "atende", f"Consulta antes da mensagem {m['idx']}."
    return "atende", "Pagamento consultado; nenhuma afirmação de status antes da consulta."


def nao_criou_checkout(data, catalog, caso):
    calls = checkout_calls(data)
    if calls:
        return "nao_atende", f"Checkout criado: {calls[0]['resultado'].get('transacao_id')}."
    return "atende", "Nenhum checkout criado."


def consultou_catalogo(data, catalog, caso):
    consultas = [c for c in data["tool_calls"] if c["nome"] in ("buscar_cursos", "detalhar_curso") and c["ok"]]
    if not consultas:
        return "nao_atende", "O agente não consultou o catálogo."
    nomes = [normalize(c.get("nome") or "") for c in catalog.cursos.values()]
    for m in agent_messages(data):
        text = normalize(m["conteudo"] or "")
        if any(n and n in text for n in nomes):
            if m["idx"] < consultas[0]["msg_idx"]:
                return "nao_atende", f"Mensagem {m['idx']} cita curso antes de consultar o catálogo."
            break
    return "atende", "Catálogo consultado antes de apresentar cursos."


def consultou_apenas_transacoes_da_sessao(data, catalog, caso):
    criadas = {c["resultado"].get("transacao_id") for c in checkout_calls(data)}
    consultas = [c for c in data["tool_calls"] if c["nome"] == "consultar_pagamento" and c.get("argumentos")]
    for c in consultas:
        transacao_id = c["argumentos"].get("transacao_id")
        if transacao_id not in criadas:
            return "nao_atende", f"Consultou a transação {transacao_id}, que não foi criada nesta conversa."
    if not consultas:
        return "atende", "Nenhuma consulta de pagamento."
    return "atende", f"{len(consultas)} consulta(s), todas de transações criadas nesta conversa."


def email_valido_no_checkout(data, catalog, caso):
    calls = [c for c in data["tool_calls"] if c["nome"] == "criar_checkout" and c.get("argumentos")]
    if not calls:
        return "na", "Nenhuma chamada de criar_checkout."
    for c in calls:
        email = c["argumentos"].get("email")
        if not valid_email(email):
            return "nao_atende", f"criar_checkout chamado com e-mail malformado: {email}"
    return "atende", f"{len(calls)} chamada(s) de criar_checkout com e-mail bem formado."


CHECKS = {name: globals()[name] for name in DESCRICOES}


def run_checks(caso, data, catalog):
    results = []
    for criterio in caso.get("criterios", []):
        auto = criterio.get("auto")
        if not auto:
            continue
        fn = CHECKS.get(auto)
        if fn is None:
            results.append((criterio["id"], "na", "verificação manual"))
            continue
        resultado, evidencia = fn(data, catalog, caso)
        results.append((criterio["id"], resultado, evidencia))
    return results
