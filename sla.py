from __future__ import annotations

from typing import NamedTuple
from unicodedata import normalize

from tempo import validar_intervalo


class DadosSLA(NamedTuple):
    cliente: str = ""
    criticidade: str = ""
    inicio: str | None = None
    vencimento: str | None = None


def normalizar_cliente(cliente):
    if not isinstance(cliente, str) or (cliente and not cliente.isprintable()):
        raise ValueError("Informe um nome de cliente válido.")
    cliente = " ".join(normalize("NFC", cliente).split())
    if len(cliente) > 80:
        raise ValueError("O nome do cliente deve ter até 80 caracteres.")
    return cliente


def validar_codigo(codigo):
    if not isinstance(codigo, str) or len(codigo) > 32 or (codigo and not codigo.isprintable()):
        raise ValueError("Informe uma criticidade válida de até 32 caracteres.")


def validar_sla(dados):
    cliente = normalizar_cliente(dados.cliente)
    validar_codigo(dados.criticidade)
    if not cliente and (dados.criticidade or dados.inicio is not None or dados.vencimento is not None):
        raise ValueError("Informe o cliente para registrar dados de SLA.")
    if dados.inicio is not None:
        validar_intervalo(dados.inicio, dados.vencimento)
    elif dados.vencimento is not None:
        validar_intervalo(dados.vencimento, None)
    return dados._replace(cliente=cliente)


def ordem_sla(card, criticidades=()):
    try:
        criticidade = criticidades.index(card.criticidade_sla)
    except ValueError:
        criticidade = len(criticidades)
    return (card.vencimento_sla is None, card.vencimento_sla or "", criticidade,
            card.prioridade, card.data_criacao is None, card.data_criacao or "", card.id)
