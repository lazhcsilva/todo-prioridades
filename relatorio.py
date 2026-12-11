from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from redmine import numero_do_card


def exportar_chamados(repositorio, destino):
    if destino.exists() and destino.samefile(repositorio.caminho):
        raise ValueError("Escolha um arquivo diferente do banco de tarefas.")

    linhas = ["Chamados atuais:", "", "Número do chamado | Cliente | Prioridade | Data de abertura | Status"]
    total = 0
    for card in repositorio.listar():
        if card.concluida:
            continue
        numero = numero_do_card(card.titulo, card.numero_chamado, card.link_chamado)
        if not numero:
            continue
        cliente = card.cliente or "Não informado"
        abertura = date.fromisoformat(card.data_criacao).strftime("%d/%m/%Y") if card.data_criacao else "Não informada"
        status = card.status_redmine or "Sem status"
        linhas.append(f"#{numero} | {cliente} | {card.prioridade + 1} | {abertura} | {status}")
        total += 1

    if not total:
        linhas.append("Nenhum chamado pendente.")

    temporario = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destino.parent, delete=False) as arquivo:
            temporario = Path(arquivo.name)
            arquivo.write("\n".join(linhas) + "\n")
        temporario.replace(destino)
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)
    return total
