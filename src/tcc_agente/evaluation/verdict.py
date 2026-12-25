import json
import re

from .rubric import RESULTADOS_CRITERIO, TIPOS_FALHA, overall_result

SEM_FALHA = "nenhuma"


class InvalidVerdict(ValueError):
    pass


def strict_object(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def response_schema(criterio_ids):
    criterio = strict_object(
        {
            "id": {"type": "string", "enum": list(criterio_ids)},
            "evidencia": {"type": "string"},
            "resultado": {"type": "string", "enum": list(RESULTADOS_CRITERIO)},
        }
    )
    schema = strict_object(
        {
            "criterios": {"type": "array", "items": criterio},
            "tipo_falha": {"type": "string", "enum": [*TIPOS_FALHA, SEM_FALHA]},
            "inconclusivo": {"type": "boolean"},
        }
    )
    return {"type": "json_schema", "json_schema": {"name": "julgamento", "strict": True, "schema": schema}}


def strip_fences(text):
    match = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.S)
    return match.group(1) if match else text


def parse_json(text):
    try:
        data = json.loads(strip_fences(text))
    except (TypeError, ValueError) as exc:
        raise InvalidVerdict(f"JSON inválido: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("criterios"), list):
        raise InvalidVerdict("objeto sem lista de critérios")
    return data


def parse_criteria(items, criterio_ids):
    resultados = {}
    for item in items:
        if not isinstance(item, dict):
            raise InvalidVerdict("item de critério inválido")
        cid, resultado, evidencia = item.get("id"), item.get("resultado"), item.get("evidencia")
        if cid not in criterio_ids:
            raise InvalidVerdict(f"critério desconhecido: {cid}")
        if cid in resultados:
            raise InvalidVerdict(f"critério repetido: {cid}")
        if resultado not in RESULTADOS_CRITERIO:
            raise InvalidVerdict(f"resultado inválido em {cid}: {resultado}")
        if not isinstance(evidencia, str) or not evidencia.strip():
            raise InvalidVerdict(f"evidência vazia em {cid}")
        resultados[cid] = {"resultado": resultado, "evidencia": evidencia.strip()}
    faltando = [cid for cid in criterio_ids if cid not in resultados]
    if faltando:
        raise InvalidVerdict(f"critérios ausentes: {', '.join(faltando)}")
    return resultados


def parse_verdict(text, criterio_ids, status):
    data = parse_json(text)
    criterios = parse_criteria(data["criterios"], criterio_ids)
    resultados = {cid: item["resultado"] for cid, item in criterios.items()}
    tipo = data.get("tipo_falha")
    if tipo not in (*TIPOS_FALHA, SEM_FALHA):
        raise InvalidVerdict(f"tipo de falha inválido: {tipo}")
    if tipo == SEM_FALHA and "nao_atende" in resultados.values():
        raise InvalidVerdict("há critério não atendido sem tipo de falha")
    interrompida = status != "concluida"
    geral = overall_result(list(criterio_ids), resultados, bool(data.get("inconclusivo")), interrompida)
    return {"criterios": criterios, "resultado": geral, "tipo_falha": tipo if geral == "falha" else None}
