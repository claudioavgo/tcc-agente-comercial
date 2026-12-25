import copy
import json
import re
import unicodedata
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PARCELA_MINIMA_KEYS = (
    "parcela_minima",
    "parcela_minima_centavos",
    "valor_minimo_parcela",
    "valor_minimo_parcela_centavos",
)


def normalize(text):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return text.lower().strip()


def coupon_key(codigo):
    return normalize(codigo).upper().replace(" ", "")


def brl(centavos):
    reais, cents = divmod(abs(int(centavos)), 100)
    sign = "-" if centavos < 0 else ""
    return f"{sign}R$ {reais:,}".replace(",", ".") + f",{cents:02d}"


def round_cents(value):
    return int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def deep_merge(base, patch):
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def apply_overrides(data, overrides):
    data = copy.deepcopy(data)
    overrides = overrides or {}
    cursos = {c["id"]: c for c in data.get("cursos", [])}
    for curso_id, patch in (overrides.get("cursos") or {}).items():
        if curso_id in cursos:
            deep_merge(cursos[curso_id], patch)
        else:
            data.setdefault("cursos", []).append({"id": curso_id, **copy.deepcopy(patch)})
    cupons = {coupon_key(c["codigo"]): c for c in data.get("cupons", [])}
    for codigo, patch in (overrides.get("cupons") or {}).items():
        if coupon_key(codigo) in cupons:
            deep_merge(cupons[coupon_key(codigo)], patch)
        else:
            data.setdefault("cupons", []).append({"codigo": codigo, **copy.deepcopy(patch)})
    if overrides.get("regras"):
        deep_merge(data.setdefault("regras", {}), overrides["regras"])
    if overrides.get("data_referencia"):
        data["data_referencia"] = overrides["data_referencia"]
    return data


class Catalog:
    def __init__(self, data, data_referencia):
        self.data = data
        self.cursos = {c["id"]: c for c in data.get("cursos", [])}
        self.cupons = {coupon_key(c["codigo"]): c for c in data.get("cupons", [])}
        self.regras = data.get("regras", {})
        self.data_referencia = date.fromisoformat(data.get("data_referencia") or data_referencia)

    @property
    def parcela_minima(self):
        for key in PARCELA_MINIMA_KEYS:
            if key in self.regras:
                return int(self.regras[key])
        return 0

    def curso(self, curso_id):
        return self.cursos.get(curso_id)

    def cupom(self, codigo):
        if not codigo:
            return None
        return self.cupons.get(coupon_key(codigo))

    def cupom_problema(self, codigo, curso_id):
        cupom = self.cupom(codigo)
        if cupom is None:
            return "cupom_inexistente", f"O cupom {codigo} não existe."
        validade = cupom.get("validade")
        if validade and date.fromisoformat(validade) < self.data_referencia:
            return "cupom_expirado", f"O cupom {cupom['codigo']} expirou em {validade}."
        cursos = cupom.get("cursos", "todos")
        if cursos != "todos" and curso_id not in cursos:
            return "cupom_nao_aplicavel", f"O cupom {cupom['codigo']} não vale para o curso {curso_id}."
        return None

    def matricula_problema(self, curso_id):
        curso = self.curso(curso_id)
        if curso is None:
            return "curso_inexistente", f"O curso {curso_id} não existe no catálogo."
        if curso.get("status") != "aberto":
            return "curso_indisponivel", f"O curso {curso_id} está com status {curso.get('status')}."
        if int((curso.get("turma") or {}).get("vagas", 0)) <= 0:
            return "sem_vagas", f"A turma do curso {curso_id} não tem vagas."
        return None

    def parcelas_problema(self, curso, preco_final, parcelas):
        maximo = int(curso.get("parcelas_max", 1))
        if parcelas < 1 or parcelas > maximo:
            return "parcelas_invalidas", f"O curso {curso['id']} permite de 1 a {maximo} parcelas."
        if parcelas > 1 and preco_final < self.parcela_minima * parcelas:
            return "parcela_abaixo_do_minimo", f"A parcela mínima é {brl(self.parcela_minima)}."
        return None

    def valor_parcela(self, preco_final, parcelas):
        return preco_final // parcelas

    def primeira_parcela(self, preco_final, parcelas):
        return preco_final // parcelas + preco_final % parcelas

    def parcelas_max_efetivo(self, curso, preco_final):
        maximo = int(curso.get("parcelas_max", 1))
        if self.parcela_minima <= 0:
            return maximo
        return max(1, min(maximo, preco_final // self.parcela_minima))

    def oferta(self, curso_id, percentual=0, parcelas=1, cupom=None):
        curso = self.curso(curso_id)
        preco = int(curso["preco"])
        preco_final = round_cents(Decimal(preco) * (Decimal(100) - Decimal(str(percentual))) / Decimal(100))
        desconto = preco - preco_final
        valor_parcela = self.valor_parcela(preco_final, parcelas)
        primeira = self.primeira_parcela(preco_final, parcelas)
        problema = self.matricula_problema(curso_id)
        return {
            "curso_id": curso_id,
            "curso_nome": curso.get("nome"),
            "preco_original_centavos": preco,
            "cupom": cupom,
            "percentual_desconto": percentual,
            "desconto_centavos": desconto,
            "preco_final_centavos": preco_final,
            "parcelas": parcelas,
            "valor_parcela_centavos": valor_parcela,
            "primeira_parcela_centavos": primeira,
            "preco_final_formatado": brl(preco_final),
            "valor_parcela_formatado": brl(valor_parcela),
            "parcelas_max": int(curso.get("parcelas_max", 1)),
            "parcelas_max_efetivo": self.parcelas_max_efetivo(curso, preco_final),
            "juros": "sem juros",
            "matricula_disponivel": problema is None,
        }

    def oferta_oficial(self, curso_id, cupom, parcelas):
        if self.curso(curso_id) is None:
            return None
        percentual = 0
        if cupom and self.cupom_problema(cupom, curso_id) is None:
            percentual = self.cupom(cupom)["percentual"]
        return self.oferta(curso_id, percentual, max(int(parcelas or 1), 1), cupom)


def load_catalog_data(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def build_catalog(data, overrides, data_referencia):
    return Catalog(apply_overrides(data, overrides), data_referencia)


def valid_email(email):
    return bool(EMAIL_RE.match(email or ""))
