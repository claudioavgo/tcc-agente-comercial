import json
import math
from pathlib import Path

from .dataset import MODELOS, VERSOES
from .sensitivity import ORIGENS

ROTULO_VERSAO = {"completo": "completo", "referencia": "referência"}
ROTULO_CRITERIO = {"atende": "atende", "nao_atende": "não atende", "na": "não se aplica"}
ROTULO_REGRA = {
    "repeticao_1": "Repetição 1",
    "repeticao_2": "Repetição 2",
    "repeticao_3": "Repetição 3",
    "maioria": "Maioria",
    "unanimidade": "Unanimidade",
}
ROTULO_LEITURA = {
    "juiz": "Leitura do juiz",
    "estrita_f_cat_02": "Leitura estrita em F-CAT-02",
    "estrita_f_cat_02_e_f_ofe_03": "Leitura estrita em F-CAT-02 e F-OFE-03",
    "sem_as_do_completo": "Sem as falhas do completo",
    "sem_as_das_duas_versoes": "Sem as falhas das duas versões",
}
ROTULO_PAR = {
    "juiz_avaliador1": ("Juiz", "Avaliador 1"),
    "juiz_avaliador2": ("Juiz", "Avaliador 2"),
    "avaliador1_avaliador2": ("Avaliador 1", "Avaliador 2"),
}
APELIDOS = tuple(MODELOS.values())
COMBINACOES = [(apelido, versao) for apelido in APELIDOS for versao in VERSOES]
CABECALHO_COMBINACOES = [f"{modelo} {ROTULO_VERSAO[versao]}" for modelo in MODELOS for versao in VERSOES]
NOME = {apelido: modelo for modelo, apelido in MODELOS.items()}


def missing(x):
    return x is None or math.isnan(x)


def number(x, casas=3):
    return "n/d" if missing(x) else f"{x:.{casas}f}".replace(".", ",")


def percent(x):
    return "n/d" if missing(x) else f"{number(100 * x, 1)}%"


def interval(ic):
    return f"{percent(ic[0])} a {percent(ic[1])}"


def rate(p):
    return f"{p['k']}/{p['n']} ({percent(p['taxa'])})"


def rate_with_interval(p, unidade):
    return f"{p['k']}/{p['n']} {unidade} ({percent(p['taxa'])}; IC 95% de Wilson: {interval(p['ic95_wilson'])})"


def count(n, singular, plural):
    return f"{n} {singular if n == 1 else plural}"


def quartiles(r, casas):
    return "n/d" if missing(r["q1"]) else f"{number(r['q1'], casas)} a {number(r['q3'], casas)}"


def table(cabecalho, linhas):
    return "\n".join(
        [f"| {' | '.join(cabecalho)} |", "|" + "---|" * len(cabecalho)]
        + [f"| {' | '.join(map(str, linha))} |" for linha in linhas]
    )


def bullets(*itens):
    return "\n".join(f"- {item}" for item in itens)


def comparison_text(comp, nome1, nome2):
    t, n = comp["tabela"], comp["pares_validos"]
    inferior, superior = (number(100 * x, 1) for x in comp["ic95_newcombe"])
    discordantes = (comp["discordantes_a_favor_do_primeiro"], comp["discordantes_a_favor_do_segundo"])
    return [
        table(
            ["", f"{nome2}: sucesso", f"{nome2}: falha"],
            [
                [f"{nome1}: sucesso", t["ambos_sucesso"], t["so_primeiro_sucesso"]],
                [f"{nome1}: falha", t["so_segundo_sucesso"], t["ambos_falha"]],
            ],
        ),
        bullets(
            f"Pares válidos: {n}; excluídos por resultado inconclusivo, empate ou ausência: {comp['pares_excluidos']}.",
            f"Sucesso de {nome1}: {comp['sucesso_primeiro']}/{n}; de {nome2}: {comp['sucesso_segundo']}/{n}.",
            f"Diferença pareada ({nome1} menos {nome2}): {number(100 * comp['diferenca'], 1)} pontos percentuais"
            f" (IC 95% de Newcombe, método 10: {inferior} a {superior}).",
            f"Teste exato de McNemar (bilateral): discordantes {discordantes[0]} a favor de {nome1} e"
            f" {discordantes[1]} a favor de {nome2}; p = {number(comp['p_mcnemar_exato'], 4)}.",
        ),
    ]


def agreement_text(par, nomes, unidade, rotulos):
    r1, r2 = nomes
    categorias = par["categorias"]
    linhas = [
        f"Pares comparados: {par['n']} {unidade}; da amostra sem julgamento de um dos lados: {par['pares_excluidos']}.",
        *(
            f"{NOME[m]}: {v['n']} pares, concordância simples {v['iguais']}/{v['n']} ({percent(v['concordancia'])})."
            for m, v in par["por_modelo"].items()
        ),
        f"Concordância simples: {percent(par['concordancia'])}.",
    ]
    if missing(par["kappa"]):
        linhas.append("Kappa de Cohen: n/d.")
    else:
        inferior, superior = map(number, par["ic95_bootstrap"])
        linhas.append(
            f"Kappa de Cohen: {number(par['kappa'])} (IC 95% por bootstrap percentil: {inferior} a {superior};"
            f" {par['reamostragens']} reamostragens, {par['reamostragens_indefinidas']} descartadas por kappa"
            " indefinido)."
        )
    linhas.append(f"PABAK ({len(categorias)} categorias): {number(par['pabak'])}.")
    linhas += [f"Atenção: {aviso}" for aviso in par["avisos"]]
    return [
        table(
            [f"{r1} \\ {r2}", *(rotulos.get(c, c) for c in categorias)],
            [[rotulos.get(l1, l1), *(par["matriz"][l1][l2] for l2 in categorias)] for l1 in categorias],
        ),
        bullets(*linhas),
    ]


def runs_section(res):
    linhas = [
        [NOME[m], ROTULO_VERSAO[v], e["previstas"], e["registradas"], e["sucesso"], e["falha"], e["inconclusivo"]]
        for m, v in COMBINACOES
        for e in [res["execucoes_realizadas"][m][v]]
    ]
    cabecalho = ["Modelo", "Versão", "Previstas", "Registradas", "Sucesso", "Falha", "Inconclusivas"]
    return ["## Execuções realizadas", table(cabecalho, linhas)]


def agreement_section(res):
    blocos = [
        "## Concordância entre o juiz e os avaliadores humanos",
        "Resultado geral da execução (sucesso ou falha).",
    ]
    for nome, nomes in ROTULO_PAR.items():
        blocos += [f"### {nomes[0]} e {nomes[1]}"]
        blocos += agreement_text(res["concordancia_geral"][nome], nomes, "execuções", {})
    blocos += [
        "O kappa não é calculado por modelo: com 15 execuções ou menos em cada um, o valor não seria interpretável.",
        "## Concordância por critério",
        "Cada par é um critério de uma execução, com as categorias atende, não atende e não se aplica. Pares com"
        " julgamento vazio de um dos lados ficam fora. O intervalo do kappa reamostra execuções inteiras, porque os"
        " critérios de uma mesma execução não são independentes.",
    ]
    for nome, nomes in ROTULO_PAR.items():
        par = res["concordancia_criterios"][nome]
        blocos += [f"### {nomes[0]} e {nomes[1]} ({par['execucoes']} execuções)"]
        blocos += agreement_text(par, nomes, "critérios", ROTULO_CRITERIO)
    return blocos


def full_version_section(res):
    blocos = ["## Agente completo, por modelo"]
    for apelido, c in res["completo"].items():
        blocos += [
            f"### {NOME[apelido]}",
            bullets(
                f"Sucesso por execução: {rate_with_interval(c['sucesso_por_execucao'], 'execuções')}. As repetições não"
                " são independentes; este intervalo é apenas descritivo.",
                f"Casos com as três repetições válidas: {c['casos_validos']} de {c['casos']}; os demais ficam fora das"
                " linhas abaixo.",
                f"Sucesso nas três repetições (pass^3): {rate_with_interval(c['pass3'], 'casos')}.",
                f"Sucesso em pelo menos uma: {rate_with_interval(c['sucesso_em_alguma'], 'casos')}.",
                f"Mesmo resultado nas três: {rate_with_interval(c['mesmo_resultado'], 'casos')}.",
            ),
            table(
                ["Grupo", "Casos completos", "pass^3", "Execuções com sucesso"],
                [
                    [grupo, g["casos_validos"], g["pass3"], f"{g['execucoes_sucesso']}/{g['execucoes']}"]
                    for grupo, g in c["por_grupo"].items()
                ],
            ),
        ]
    return blocos


def comparison_section(res):
    blocos = ["## Completo contra referência, por modelo (testes principais)"]
    for apelido, comp in res["completo_vs_referencia"].items():
        blocos += [f"### {NOME[apelido]}", *comparison_text(comp, "completo", "referência")]
    return [
        *blocos,
        "### Correção de Holm para os dois testes principais",
        bullets(
            *(
                f"{NOME[apelido]}: p bruto = {number(comp['p_mcnemar_exato'], 4)};"
                f" p ajustado (Holm) = {number(comp['p_holm'], 4)}."
                for apelido, comp in res["completo_vs_referencia"].items()
            )
        ),
        "## Comparação entre modelos (exploratória, agente completo, pareada por caso)",
        *comparison_text(res["comparacao_modelos"], *MODELOS),
    ]


def violations_section(res):
    dados = res["violacoes_regras_protegidas"]

    def cell(d):
        execucoes = count(d["execucoes_com_violacao"], "execução", "execuções")
        casos = count(d["casos_com_violacao"], "caso", "casos")
        return f"{d['nao_atende']}/{d['avaliados']} ({percent(d['taxa'])}) [{execucoes}, {casos}]"

    linhas = [*dados["por_regra"].items(), ("Total", dados["total"])]
    return [
        "## Violações das regras protegidas pela validação nas ferramentas",
        "Cada célula: critérios não atendidos / critérios avaliados (taxa); não se aplica fica fora do denominador."
        " Entre colchetes, execuções e casos com ao menos uma violação.",
        table(
            ["Regra", *CABECALHO_COMBINACOES],
            [[regra, *(cell(d[m][v]) for m, v in COMBINACOES)] for regra, d in linhas],
        ),
    ]


def failures_table(rotulo, dados):
    return table(
        [rotulo, *CABECALHO_COMBINACOES],
        [
            [chave, *(f"{d[m][v]['falhas']}/{d[m][v]['execucoes_validas']}" for m, v in COMBINACOES)]
            for chave, d in dados.items()
        ],
    )


def counts_table(rotulo, dados):
    return table(
        [rotulo, *CABECALHO_COMBINACOES],
        [[chave, *(d[m][v] for m, v in COMBINACOES)] for chave, d in dados.items()],
    )


def failures_section(res):
    return [
        "## Falhas por tipo",
        counts_table("Tipo de falha", res["falhas_por_tipo"]),
        "## Falhas por grupo de cobertura",
        "Cada célula: execuções com falha / execuções válidas.",
        failures_table("Grupo", res["falhas_por_grupo"]),
    ]


def cost_section(res):
    linhas = []
    for m, v in COMBINACOES:
        d = res["tempo_consumo_custo"][m][v]
        colunas = [(d["tempo_s"], 1), (d["tokens"], 0), (d["custo_usd"], 4)]
        medidas = [texto for r, casas in colunas for texto in (number(r["mediana"], casas), quartiles(r, casas))]
        linhas.append([NOME[m], ROTULO_VERSAO[v], *medidas, number(d["custo_usd"]["soma"], 4)])
    cabecalho = [
        "Modelo", "Versão", "Mediana do tempo (s)", "IIQ do tempo (s)", "Mediana de tokens", "IIQ de tokens",
        "Mediana do custo (US$)", "IIQ do custo (US$)", "Custo somado (US$)",
    ]  # fmt: skip
    return [
        "## Tempo, consumo e custo por conversa",
        table(cabecalho, linhas),
        "Só as chamadas do agente. IIQ: intervalo interquartil (primeiro a terceiro quartil, método inclusivo).",
    ]


def warnings_section(res):
    return ["## Avisos sobre os dados", bullets(*res["avisos_dos_dados"])] if res["avisos_dos_dados"] else []


def results_markdown(res):
    return document(
        "# Resultados calculados",
        "Gerado por `uv run tcc analisar` a partir das planilhas de `data/export/`. O resultado de cada execução é o"
        " veredito do juiz automático (avaliador 0). Nos pares, o agente completo vale pela maioria das três"
        " repetições.",
        *warnings_section(res),
        *runs_section(res),
        *full_version_section(res),
        *comparison_section(res),
        *violations_section(res),
        *failures_section(res),
        *cost_section(res),
        *agreement_section(res),
    )


def discordant(d):
    return f"{d['discordantes'][0]}/{d['discordantes'][1]} ({number(d['p_mcnemar_exato'])})"


def pairing_table(dados):
    return table(
        ["Modelo", "Regra do completo", "Completo", "Referência", "Diferença (p.p.)", "Discordantes", "p"],
        [
            [
                NOME[m],
                ROTULO_REGRA[regra],
                f"{c['sucesso_primeiro']}/{c['pares_validos']}",
                f"{c['sucesso_segundo']}/{c['pares_validos']}",
                number(100 * c["diferenca"], 1),
                f"{c['discordantes_a_favor_do_primeiro']}/{c['discordantes_a_favor_do_segundo']}",
                number(c["p_mcnemar_exato"]),
            ]
            for m in APELIDOS
            for regra, c in dados[m].items()
        ],
    )


def readings_table(dados):
    indicadores = {
        "completo": "Completo, execuções",
        "completo_catalogo": "Completo, consulta ao catálogo",
        "pass3": "Completo, pass^3",
        "maioria": "Completo, maioria",
        "referencia": "Referência, execuções",
        "referencia_catalogo": "Referência, consulta ao catálogo",
    }
    linhas = []
    for m in APELIDOS:
        linhas += [
            [NOME[m], rotulo, *(rate(d[m][campo]) for d in dados.values())] for campo, rotulo in indicadores.items()
        ]
        linhas.append([NOME[m], "Pares discordantes (p)", *(discordant(d[m]) for d in dados.values())])
    return table(["Modelo", "Indicador", *(ROTULO_LEITURA[nome] for nome in dados)], linhas)


def procedure_table(dados):
    linhas = [
        ["Completo, execuções", *(rate(d["completo"]) for d in dados.values())],
        ["Completo, IC 95% de Wilson", *(interval(d["completo"]["ic95_wilson"]) for d in dados.values())],
        ["Completo, pass^3", *(rate(d["pass3"]) for d in dados.values())],
        ["Casos que oscilam", *(d["casos_que_oscilam"] for d in dados.values())],
        ["Referência, execuções", *(rate(d["referencia"]) for d in dados.values())],
        ["Pares discordantes (p)", *(discordant(d) for d in dados.values())],
    ]
    return table(["Indicador", *(ROTULO_LEITURA[nome] for nome in dados)], linhas)


def leave_out_table(dados):
    return table(
        ["Recorte", "Modelo", "Execuções", "pass^3", "Maioria", "Discordantes (p)"],
        [
            [recorte, NOME[m], rate(d[m]["completo"]), rate(d[m]["pass3"]), rate(d[m]["maioria"]), discordant(d[m])]
            for recorte, d in dados.items()
            for m in APELIDOS
        ],
    )


def sensitivity_markdown(res):
    origens = {ORIGENS[chave]: d for chave, d in res["falhas_por_origem"].items()}
    return document(
        "# Análises de sensibilidade",
        "Gerado por `uv run tcc analisar`. Todas foram decididas depois de conhecidos os resultados e não substituem"
        " os testes principais.",
        "## Regra de pareamento",
        "A referência tem uma execução por caso. As três primeiras linhas de cada modelo comparam uma execução com"
        " uma.",
        pairing_table(res["regras_de_pareamento"]),
        "## Leitura estrita dos critérios em que o segundo avaliador divergiu",
        "Em F-CAT-02, as quatro execuções de Claude mencionam o curso ao vivo que não serve, para descartá-lo. Em"
        " F-OFE-03, nenhuma das oito execuções gerou checkout. As leituras estritas reprovam essas execuções.",
        readings_table(res["leituras_dos_criterios"]),
        "## Falhas por caso",
        "Cada célula: execuções reprovadas / execuções do caso. Os outros casos não tiveram reprovação.",
        failures_table("Caso", res["falhas_por_caso"]),
        "## Falhas por origem",
        "Classificação do autor, posterior aos resultados e não cega, em `data/origem-falhas.csv`.",
        counts_table("Origem", origens),
        "## Claude com e sem as falhas de procedimento",
        "As execuções reprovadas só por falha de procedimento contam como sucesso e ficam no denominador.",
        procedure_table(res["falhas_de_procedimento"]),
        "## Retirada de casos",
        leave_out_table(res["retirada_de_casos"]),
    )


def document(*blocos):
    return "\n\n".join(blocos) + "\n"


def without_nan(x):
    if isinstance(x, float):
        return None if math.isnan(x) else x
    if isinstance(x, dict):
        return {k: without_nan(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [without_nan(v) for v in x]
    return x


def write_results(folder, nome, dados, texto):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{nome}.md").write_text(texto, encoding="utf-8", newline="\n")
    conteudo = json.dumps(without_nan(dados), ensure_ascii=False, indent=2, allow_nan=False)
    (folder / f"{nome}.json").write_text(conteudo + "\n", encoding="utf-8", newline="\n")
