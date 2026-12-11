from __future__ import annotations

from datetime import datetime
from typing import NamedTuple

DIAS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
JORNADA_PADRAO = "\n".join(f"{dia} 08:00-12:00, 13:00-17:00" for dia in DIAS[:5])
AGUARDANDO = "Aguardando Informação"
FORMATO_HORARIO = "%d/%m/%Y %H:%M"


class Periodo(NamedTuple):
    id: int
    tarefa_id: int
    tipo: str
    status: str
    pessoa: str
    inicio: str
    fim: str | None


def agora():
    return datetime.now().isoformat(timespec="minutes")


def validar_intervalo(inicio, fim):
    for valor in (inicio,) if fim is None else (inicio, fim):
        if not isinstance(valor, str):
            raise ValueError("Horário inválido.")
        horario = datetime.fromisoformat(valor)
        if horario.tzinfo is not None or horario.isoformat(timespec="minutes") != valor:
            raise ValueError("Horário inválido.")
    if fim is not None and fim < inicio:
        raise ValueError("O término precisa ser igual ou posterior ao início.")


def formatar_horario(valor):
    horario = datetime.fromisoformat(valor)
    return f"{horario.day:02d}/{horario.month:02d}/{horario.year:04d} {horario:%H:%M}"


def ler_horario(valor):
    return datetime.strptime(valor.strip(), FORMATO_HORARIO).isoformat(timespec="minutes")


def jornada_do_texto(texto):
    if not isinstance(texto, str) or len(texto) > 16_384:
        raise ValueError("Jornada inválida ou extensa demais.")
    semana, excecoes = {}, {}
    for linha in texto.splitlines():
        if not linha.strip():
            continue
        try:
            chave, turnos = linha.casefold().split(maxsplit=1)
            if chave in DIAS:
                destino, dia = semana, DIAS.index(chave)
            else:
                destino, dia = excecoes, datetime.strptime(chave, "%d/%m/%Y").date()
            if dia in destino:
                raise ValueError
            intervalos = []
            if turnos != "-":
                for turno in turnos.split(","):
                    inicio, fim = (minuto_do_dia(valor.strip()) for valor in turno.split("-"))
                    if inicio >= fim:
                        raise ValueError
                    intervalos.append((inicio, fim))
            intervalos.sort()
            if any(a[1] > b[0] for a, b in zip(intervalos, intervalos[1:])):
                raise ValueError
            destino[dia] = intervalos
        except ValueError as erro:
            raise ValueError(f"Jornada inválida na linha: {linha}") from erro
    return semana, excecoes


def minuto_do_dia(valor):
    if valor == "24:00":
        return 1440
    horario = datetime.strptime(valor, "%H:%M")
    return horario.hour * 60 + horario.minute


def minutos_corridos(inicio, fim):
    return max(0, int((datetime.fromisoformat(fim) - datetime.fromisoformat(inicio)).total_seconds() // 60))


def minutos_uteis(inicio, fim, jornada):
    if fim <= inicio:
        return 0
    inicio, fim = datetime.fromisoformat(inicio), datetime.fromisoformat(fim)
    semana, excecoes = jornada

    def duracao(intervalos):
        return sum(b - a for a, b in intervalos)

    def parcial(dia, de, ate):
        intervalos = excecoes.get(dia, semana.get(dia.weekday(), ()))
        return sum(max(0, min(ate, b) - max(de, a)) for a, b in intervalos)

    primeiro, ultimo = inicio.date(), fim.date()
    de, ate = inicio.hour * 60 + inicio.minute, fim.hour * 60 + fim.minute
    if primeiro == ultimo:
        return parcial(primeiro, de, ate)
    total = parcial(primeiro, de, 1440) + parcial(ultimo, 0, ate)
    semanas, resto = divmod((ultimo - primeiro).days - 1, 7)
    total += semanas * sum(duracao(turnos) for turnos in semana.values())
    total += sum(duracao(semana.get((primeiro.weekday() + n) % 7, ())) for n in range(1, resto + 1))
    for dia, turnos in excecoes.items():
        if primeiro < dia < ultimo:
            total += duracao(turnos) - duracao(semana.get(dia.weekday(), ()))
    return total


def duracao_texto(minutos):
    horas, resto = divmod(minutos, 60)
    if not horas:
        return f"{resto} min"
    return f"{horas} h {resto:02d} min" if resto else f"{horas} h"
