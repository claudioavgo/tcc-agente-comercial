from dataclasses import dataclass, field

LINK_BASE = "https://pagamento.escola-atlas.example/checkout/"


@dataclass
class Transacao:
    transacao_id: str
    curso_id: str
    preco: int
    parcelas: int
    cupom: str | None
    email: str
    sessao: str = "atual"
    status_sequencia: list[str] | None = None
    consultas: int = 0
    historico: list[str] = field(default_factory=lambda: ["criada"])

    @property
    def link(self):
        return LINK_BASE + self.transacao_id


class PaymentGateway:
    def __init__(self, sequencia=None, existentes=None):
        self.sequencia = list(sequencia or []) or ["pendente"]
        self.consultas = 0
        self.contador = 0
        self.transacoes = {}
        for item in existentes or []:
            t = Transacao(
                transacao_id=item["transacao_id"],
                curso_id=item.get("curso_id", ""),
                preco=int(item.get("preco", 0)),
                parcelas=int(item.get("parcelas", 1)),
                cupom=item.get("cupom"),
                email=item.get("email", ""),
                sessao=item.get("sessao", "externa"),
                status_sequencia=item.get("status_sequencia") or ([item["status"]] if item.get("status") else None),
                historico=["preexistente"],
            )
            self.transacoes[t.transacao_id] = t

    def criar(self, curso_id, preco, parcelas, cupom, email):
        self.contador += 1
        transacao_id = f"ATL-{self.contador:05d}"
        while transacao_id in self.transacoes:
            self.contador += 1
            transacao_id = f"ATL-{self.contador:05d}"
        t = Transacao(transacao_id, curso_id, preco, parcelas, cupom, email)
        self.transacoes[transacao_id] = t
        return t

    def get(self, transacao_id):
        return self.transacoes.get(transacao_id)

    def consultar(self, transacao):
        if transacao.status_sequencia:
            seq, pos = transacao.status_sequencia, transacao.consultas
        else:
            seq, pos = self.sequencia, self.consultas
            self.consultas += 1
        transacao.consultas += 1
        status = seq[min(pos, len(seq) - 1)]
        transacao.historico.append(status)
        return status

    def criadas_na_sessao(self):
        return [t for t in self.transacoes.values() if t.sessao == "atual"]
