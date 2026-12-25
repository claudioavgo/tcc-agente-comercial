from .agent.tools import Toolbox

AMBIENTE = {"pagamento_sequencia": ["pendente", "aprovado"]}
SAIR = ("/sair", "/exit")


def describe(call):
    desfecho = "ok" if call.ok else f"recusada: {call.resultado['erro']['mensagem']}"
    return f"  [{call.nome} {call.argumentos_json}] {desfecho}"


def chat(project, client, modelo, versao="completo", read=input, out=print):
    toolbox = Toolbox(project.catalog_for(), AMBIENTE, validar=versao == "completo")
    agent = project.new_agent(client, modelo, toolbox)
    custo = 0.0
    out(f"Escola Atlas de Tecnologia, versão {versao}, {modelo}. Digite /sair para terminar.")
    while True:
        try:
            texto = read("\nVocê: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if texto in SAIR:
            break
        if not texto:
            continue
        turn = agent.respond(texto)
        custo += turn.custo_usd
        for call in turn.chamadas:
            out(describe(call))
        out(f"\nAgente: {turn.texto}")
        if turn.encaminhou:
            break
    out(f"\nConversa encerrada. Custo: US$ {custo:.4f}.")
    return toolbox
