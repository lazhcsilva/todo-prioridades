from datetime import date
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from redmine import STATUS_REDMINE, validar_chamado
from repositorio import validar_chamados_unicos
from tarefas import Card, LIMITES_TEXTO, PRIORIDADES, validar_tamanho_campos


LIMITE_BACKUP_BYTES = 16 * 1024 * 1024
LIMITE_CARDS = 10_000

def exportar(repositorio, destino):
    if destino.exists() and destino.samefile(repositorio.caminho):
        raise ValueError("Escolha um arquivo diferente do banco de tarefas.")
    tarefas = repositorio.listar()
    if len(tarefas) > LIMITE_CARDS:
        raise ValueError("O backup excede o limite de 10.000 cards.")
    dados = {"formato": "todo-prioridades", "versao": 4, "tarefas": tarefas}
    temporario = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destino.parent, delete=False
        ) as arquivo:
            temporario = Path(arquivo.name)
            json.dump(dados, arquivo, ensure_ascii=False, indent=2)
        validar_chamados_unicos(ler_backup(temporario))
        temporario.replace(destino)
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)


def restaurar(repositorio, origem):
    repositorio.substituir_todas(ler_backup(origem))


def ler_backup(origem):
    if not origem.is_file():
        raise ValueError("Selecione um arquivo JSON de backup.")
    with origem.open("rb") as arquivo:
        conteudo = arquivo.read(LIMITE_BACKUP_BYTES + 1)
    if len(conteudo) > LIMITE_BACKUP_BYTES:
        raise ValueError("O backup excede o limite de 16 MiB.")
    try:
        dados = json.loads(conteudo.decode("utf-8"))
    except RecursionError as erro:
        raise ValueError("O backup contém dados aninhados em excesso.") from erro
    if (not isinstance(dados, dict) or dados.get("formato") != "todo-prioridades"
            or type(dados.get("versao")) is not int or dados["versao"] not in (1, 2, 3, 4)
            or not isinstance(dados.get("tarefas"), list)):
        raise ValueError("O arquivo não é um backup compatível do aplicativo.")

    if len(dados["tarefas"]) > LIMITE_CARDS:
        raise ValueError("O backup excede o limite de 10.000 cards.")

    versao = dados["versao"]
    tarefas = []
    ids = set()
    for tarefa in dados["tarefas"]:
        if not isinstance(tarefa, list) or len(tarefa) != {1: 7, 2: 8, 3: 10, 4: 11}[versao]:
            raise ValueError("O backup contém um card com formato inválido.")
        if versao == 1:
            tarefa = [*tarefa, None]
        if versao < 3:
            tarefa = [*tarefa, "", ""]
        if versao < 4:
            tarefa = [*tarefa, ""]
        id_tarefa, titulo, prioridade, concluida, descricao, criacao, prazo, motivo, numero, link, status = tarefa
        if status not in ("", *STATUS_REDMINE):
            raise ValueError("O backup contém um status do Redmine inválido.")
        validar_chamado(numero, link)
        if (type(id_tarefa) is not int or not 0 < id_tarefa < 2**63 or id_tarefa in ids
                or not isinstance(titulo, str) or not titulo.strip()
                or type(prioridade) is not int or not 0 <= prioridade < len(PRIORIDADES)
                or type(concluida) is not int or concluida not in (0, 1)
                or not isinstance(descricao, str)
                or (motivo is not None and not isinstance(motivo, str))):
            raise ValueError("O backup contém dados de card inválidos.")
        for valor in (criacao, prazo):
            if valor is not None and (
                not isinstance(valor, str) or date.fromisoformat(valor).isoformat() != valor
            ):
                raise ValueError("O backup contém uma data inválida.")
        ids.add(id_tarefa)
        card = Card(*tarefa)
        validar_tamanho_campos(**{campo: getattr(card, campo) for campo in LIMITES_TEXTO})
        tarefas.append(card)
    return tarefas
