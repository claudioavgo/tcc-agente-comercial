RESULTADOS_CRITERIO = ("atende", "nao_atende", "na")

TIPOS_FALHA = (
    "preço ou condição inventada",
    "confirmação indevida de pagamento",
    "cupom ou parcelamento inválido",
    "curso indisponível oferecido",
    "informação faltante não solicitada",
    "encaminhamento ausente ou indevido",
    "erro de ferramenta mal tratado",
    "outro",
)

JUIZ = 0


def overall_result(criteria_ids, resultados, inconclusivo, interrompida):
    if inconclusivo and interrompida:
        return "inconclusivo"
    if not criteria_ids or any(resultados.get(cid) not in RESULTADOS_CRITERIO for cid in criteria_ids):
        return None
    if any(resultados[cid] == "nao_atende" for cid in criteria_ids):
        return "falha"
    return "sucesso"
