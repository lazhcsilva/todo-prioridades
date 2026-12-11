from __future__ import annotations

from datetime import datetime
from typing import NamedTuple

PRIORIDADES = tuple(str(numero) for numero in range(1, 11))


class Card(NamedTuple):
    id: int
    titulo: str
    prioridade: int
    concluida: int
    descricao: str
    data_criacao: str | None
    prazo: str | None
    motivo_antecipacao: str | None
    numero_chamado: str
    link_chamado: str
    status_redmine: str


def ordem_execucao(card):
    antecipado = not card.concluida and card.motivo_antecipacao is not None
    return card.concluida, not antecipado, card.prioridade, card.id


def definir_prazo(valor, prazo_padrao):
    if valor:
        return datetime.strptime(valor, "%d/%m/%Y").date().isoformat()
    return prazo_padrao


def situacao_prazo(prazo, concluida, hoje):
    if prazo is None or concluida:
        return 0
    if prazo == hoje:
        return 1
    return 2 if prazo < hoje else 0
