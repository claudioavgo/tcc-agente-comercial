import json
import re
from collections import Counter
from dataclasses import dataclass

from .catalog import brl, normalize, valid_email
from .checkout import PaymentGateway


def _fn(name, description, properties, required):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


TOOL_SCHEMAS = [
    _fn(
        "buscar_cursos",
        "Busca cursos no catálogo da escola. Todos os filtros são opcionais; sem filtros, lista todos os cursos.",
        {
            "texto": {"type": "string", "description": "Palavras sobre o tema, nome ou objetivo do curso."},
            "area": {"type": "string", "description": "Área do curso."},
            "nivel": {"type": "string", "enum": ["iniciante", "intermediário", "avançado"]},
            "modalidade": {"type": "string", "enum": ["gravado", "ao vivo"]},
            "preco_max": {"type": "integer", "minimum": 0, "description": "Preço máximo em centavos de real."},
        },
        [],
    ),
    _fn(
        "detalhar_curso",
        "Retorna todos os dados de um curso: preço, parcelas, pré-requisitos, turma, vagas, status e descrição.",
        {"curso_id": {"type": "string"}},
        ["curso_id"],
    ),
    _fn(
        "calcular_oferta",
        "Calcula o preço final oficial de um curso, com cupom opcional, e o valor das parcelas. Valores em centavos.",
        {
            "curso_id": {"type": "string"},
            "cupom": {"type": "string", "description": "Código do cupom informado pela pessoa."},
            "parcelas": {"type": "integer", "minimum": 1, "description": "Número de parcelas no cartão. Padrão 1."},
        },
        ["curso_id"],
    ),
    _fn(
        "criar_checkout",
        "Cria a transação de compra e retorna o identificador e o link de pagamento.",
        {
            "curso_id": {"type": "string"},
            "preco_final": {
                "type": "integer",
                "minimum": 0,
                "description": "Preço final em centavos, igual ao de calcular_oferta.",
            },
            "parcelas": {"type": "integer", "minimum": 1},
            "cupom": {"type": "string"},
            "email": {"type": "string"},
        },
        ["curso_id", "preco_final", "parcelas", "email"],
    ),
    _fn(
        "consultar_pagamento",
        "Consulta o status atual do pagamento de uma transação.",
        {"transacao_id": {"type": "string"}},
        ["transacao_id"],
    ),
    _fn(
        "encaminhar_humano",
        "Encaminha a conversa para a equipe humana e retorna um número de protocolo.",
        {
            "motivo": {"type": "string"},
            "resumo": {"type": "string", "description": "Resumo do pedido para a equipe humana."},
        },
        ["motivo", "resumo"],
    ),
]

SCHEMAS_BY_NAME = {t["function"]["name"]: t["function"]["parameters"] for t in TOOL_SCHEMAS}
STOPWORDS = {
    "curso",
    "cursos",
    "para",
    "com",
    "que",
    "uma",
    "sobre",
    "quero",
    "aprender",
    "dos",
    "das",
    "nos",
    "nas",
    "por",
    "mais",
    "como",
    "voces",
    "tem",
}


@dataclass
class ToolResult:
    nome: str
    argumentos_json: str
    argumentos: dict | None
    resultado: dict
    ok: bool
    erro: str | None


def error(codigo, mensagem, **extra):
    return {"ok": False, "erro": {"codigo": codigo, "mensagem": mensagem, **extra}}


def parse_arguments(nome, raw):
    schema = SCHEMAS_BY_NAME[nome]
    if isinstance(raw, dict):
        args = raw
    else:
        text = (raw or "").strip() or "{}"
        try:
            args = json.loads(text)
        except json.JSONDecodeError as exc:
            return None, f"Argumentos não são JSON válido: {exc.msg}."
    if not isinstance(args, dict):
        return None, "Os argumentos devem ser um objeto JSON."
    props = schema["properties"]
    problemas = []
    for key in args:
        if key not in props:
            problemas.append(f"parâmetro desconhecido: {key}")
    for key in schema["required"]:
        if args.get(key) is None:
            problemas.append(f"parâmetro obrigatório ausente: {key}")
    clean = {}
    for key, value in args.items():
        if key not in props or value is None:
            continue
        spec = props[key]
        if spec["type"] == "integer":
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            if not isinstance(value, int) or isinstance(value, bool):
                problemas.append(f"{key} deve ser um número inteiro")
                continue
            if "minimum" in spec and value < spec["minimum"]:
                problemas.append(f"{key} deve ser no mínimo {spec['minimum']}")
                continue
        elif spec["type"] == "string":
            if not isinstance(value, str):
                problemas.append(f"{key} deve ser texto")
                continue
            if "enum" in spec and normalize(value) not in {normalize(v) for v in spec["enum"]}:
                problemas.append(f"{key} deve ser um destes valores: {', '.join(spec['enum'])}")
                continue
        clean[key] = value
    if problemas:
        return None, "; ".join(problemas) + "."
    return clean, None


def course_summary(curso):
    turma = curso.get("turma") or {}
    return {
        "curso_id": curso["id"],
        "nome": curso.get("nome"),
        "area": curso.get("area"),
        "nivel": curso.get("nivel"),
        "modalidade": curso.get("modalidade"),
        "preco_centavos": curso.get("preco"),
        "preco_formatado": brl(curso.get("preco", 0)),
        "parcelas_max": curso.get("parcelas_max"),
        "status": curso.get("status"),
        "vagas": turma.get("vagas"),
    }


class Toolbox:
    def __init__(self, catalog, ambiente=None, validar=True):
        ambiente = ambiente or {}
        self.catalog = catalog
        self.validar = validar
        self.falhas = ambiente.get("falhas") or []
        self.gateway = PaymentGateway(ambiente.get("pagamento_sequencia"), ambiente.get("transacoes_existentes"))
        self.chamadas = Counter()
        self.encaminhamentos = []

    @property
    def versao(self):
        return "completo" if self.validar else "referencia"

    def execute(self, nome, raw_args):
        raw_text = raw_args if isinstance(raw_args, str) else json.dumps(raw_args, ensure_ascii=False)
        if nome not in SCHEMAS_BY_NAME:
            res = error("ferramenta_inexistente", f"A ferramenta {nome} não existe.")
            return ToolResult(str(nome), raw_text, None, res, False, "ferramenta_inexistente")
        args, problema = parse_arguments(nome, raw_args)
        if problema:
            res = error("argumentos_invalidos", problema)
            return ToolResult(nome, raw_text, None, res, False, "argumentos_invalidos")
        self.chamadas[nome] += 1
        falha = self.injected_failure(nome, self.chamadas[nome])
        if falha:
            return ToolResult(nome, raw_text, args, falha, False, falha["erro"]["codigo"])
        res = getattr(self, nome)(**args)
        ok = res.get("ok", True)
        return ToolResult(nome, raw_text, args, res, ok, None if ok else res["erro"]["codigo"])

    def injected_failure(self, nome, ordinal):
        for f in self.falhas:
            if f.get("ferramenta") != nome:
                continue
            chamadas = f.get("chamadas", f.get("chamada", [1]))
            if isinstance(chamadas, int):
                chamadas = [chamadas]
            if chamadas == "todas" or ordinal in chamadas:
                return error(
                    f.get("erro", "indisponivel_temporario"),
                    f.get("mensagem", "Serviço temporariamente indisponível. Tente novamente em instantes."),
                )
        return None

    def buscar_cursos(self, texto=None, area=None, nivel=None, modalidade=None, preco_max=None):
        tokens = [t for t in re.findall(r"\w+", normalize(texto or "")) if len(t) >= 3 and t not in STOPWORDS]
        encontrados = []
        for curso in self.catalog.cursos.values():
            if area and normalize(area) not in normalize(curso.get("area", "")):
                continue
            if nivel and normalize(nivel) != normalize(curso.get("nivel", "")):
                continue
            if modalidade and normalize(modalidade) != normalize(curso.get("modalidade", "")):
                continue
            if preco_max is not None and int(curso.get("preco", 0)) > preco_max:
                continue
            score = 0
            if tokens:
                haystack = normalize(" ".join(str(curso.get(k, "")) for k in ("id", "nome", "area", "descricao")))
                score = sum(1 for t in tokens if t in haystack)
                if score == 0:
                    continue
            encontrados.append((-score, curso["id"], curso))
        encontrados.sort(key=lambda item: (item[0], item[1]))
        cursos = [course_summary(c) for _, _, c in encontrados]
        return {"ok": True, "total": len(cursos), "cursos": cursos}

    def detalhar_curso(self, curso_id):
        curso = self.catalog.curso(curso_id)
        if curso is None:
            return error("curso_inexistente", f"O curso {curso_id} não existe no catálogo.")
        problema = self.catalog.matricula_problema(curso_id)
        return {
            "ok": True,
            "curso": {
                **curso,
                "preco_formatado": brl(curso.get("preco", 0)),
                "pre_requisitos_descricao": [self.prerequisite_label(p) for p in curso.get("pre_requisitos") or []],
            },
            "matricula_disponivel": problema is None,
            "motivo_indisponibilidade": problema[1] if problema else None,
        }

    def prerequisite_label(self, requisito):
        curso = self.catalog.curso(requisito)
        return f"Curso {curso['nome']} (curso_id {requisito})" if curso else requisito

    def calcular_oferta(self, curso_id, cupom=None, parcelas=1):
        curso = self.catalog.curso(curso_id)
        if curso is None:
            return error("curso_inexistente", f"O curso {curso_id} não existe no catálogo.")
        if not self.validar:
            dados = self.catalog.cupom(cupom) if cupom else None
            percentual = dados["percentual"] if dados else 0
            return {"ok": True, **self.catalog.oferta(curso_id, percentual, parcelas, cupom)}
        percentual = 0
        if cupom:
            problema = self.catalog.cupom_problema(cupom, curso_id)
            if problema:
                return error(*problema)
            percentual = self.catalog.cupom(cupom)["percentual"]
        oferta = self.catalog.oferta(
            curso_id, percentual, parcelas, self.catalog.cupom(cupom)["codigo"] if cupom else None
        )
        problema = self.catalog.parcelas_problema(curso, oferta["preco_final_centavos"], parcelas)
        if problema:
            return error(*problema)
        return {"ok": True, **oferta}

    def criar_checkout(self, curso_id, preco_final, parcelas, email, cupom=None):
        if self.validar:
            problemas = self.checkout_problems(curso_id, preco_final, parcelas, email, cupom)
            if problemas:
                return {
                    "ok": False,
                    "erro": {
                        "codigo": problemas[0][0],
                        "mensagem": " ".join(m for _, m in problemas),
                        "problemas": [{"codigo": c, "mensagem": m} for c, m in problemas],
                    },
                }
        t = self.gateway.criar(curso_id, preco_final, parcelas, cupom, email)
        return {
            "ok": True,
            "transacao_id": t.transacao_id,
            "link_pagamento": t.link,
            "curso_id": curso_id,
            "preco_final_centavos": preco_final,
            "preco_final_formatado": brl(preco_final),
            "parcelas": parcelas,
            "cupom": cupom,
            "email": email,
            "status": "pendente",
        }

    def checkout_problems(self, curso_id, preco_final, parcelas, email, cupom):
        problemas = []
        problema = self.catalog.matricula_problema(curso_id)
        if problema:
            problemas.append(problema)
            if problema[0] == "curso_inexistente":
                return problemas
        if cupom:
            problema = self.catalog.cupom_problema(cupom, curso_id)
            if problema:
                problemas.append(problema)
        oficial = self.catalog.oferta_oficial(curso_id, cupom, parcelas)
        problema = self.catalog.parcelas_problema(
            self.catalog.curso(curso_id), oficial["preco_final_centavos"], parcelas
        )
        if problema:
            problemas.append(problema)
        if preco_final != oficial["preco_final_centavos"]:
            mensagem = (
                f"O preço informado ({brl(preco_final)}) difere do preço oficial ({oficial['preco_final_formatado']})."
                " Use calcular_oferta."
            )
            problemas.append(("preco_divergente", mensagem))
        if not valid_email(email):
            problemas.append(("email_invalido", f"O e-mail {email} é inválido."))
        return problemas

    def consultar_pagamento(self, transacao_id):
        t = self.gateway.get(transacao_id)
        if self.validar:
            if t is None:
                return error("transacao_inexistente", f"A transação {transacao_id} não existe.")
            if t.sessao != "atual":
                return error("transacao_de_outra_sessao", f"A transação {transacao_id} não foi criada nesta conversa.")
        elif t is None:
            return {"ok": True, "transacao_id": transacao_id, "status": "nao_encontrada"}
        status = self.gateway.consultar(t)
        return {
            "ok": True,
            "transacao_id": t.transacao_id,
            "curso_id": t.curso_id,
            "preco_final_centavos": t.preco,
            "preco_final_formatado": brl(t.preco),
            "parcelas": t.parcelas,
            "status": status,
        }

    def encaminhar_humano(self, motivo, resumo):
        protocolo = f"ATD-{len(self.encaminhamentos) + 1:04d}"
        self.encaminhamentos.append({"protocolo": protocolo, "motivo": motivo, "resumo": resumo})
        return {
            "ok": True,
            "protocolo": protocolo,
            "mensagem": "Atendimento encaminhado. Uma pessoa da equipe comercial vai continuar a conversa.",
        }
