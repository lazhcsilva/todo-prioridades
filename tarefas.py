from __future__ import annotations

from datetime import datetime
from typing import NamedTuple

PRIORIDADES = tuple(str(numero) for numero in range(1, 11))

LIMITES_TEXTO = {
    "titulo": 180,
    "descricao": 32_768,
    "motivo_antecipacao": 2_048,
    "numero_chamado": 64,
    "link_chamado": 2_048,
}


def validar_tamanho_campos(**campos):
    for campo, valor in campos.items():
        limite = LIMITES_TEXTO[campo]
        if valor is not None and len(valor) > limite:
            raise ValueError(f"O campo {campo} excede o limite de {limite} caracteres.")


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
    cliente: str = ""
    criticidade_sla: str = ""
    inicio_sla: str | None = None
    vencimento_sla: str | None = None


def ordem_execucao(card):
    antecipado = not card.concluida and card.motivo_antecipacao is not None
    data = None if card.concluida else card.data_criacao
    return card.concluida, not antecipado, card.prioridade, data is None, data or "", card.id


def ler_data(valor, padrao=None):
    if valor:
        return datetime.strptime(valor, "%d/%m/%Y").date().isoformat()
    return padrao


def situacao_prazo(prazo, concluida, hoje):
    if prazo is None or concluida:
        return 0
    if prazo == hoje:
        return 1
    return 2 if prazo < hoje else 0
