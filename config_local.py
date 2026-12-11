from __future__ import annotations

import json
from typing import NamedTuple

from sla import normalizar_cliente, validar_codigo


class ConfiguracaoLocal(NamedTuple):
    clientes: tuple[str, ...] = ()
    cliente_sla: str = ""
    criticidades: tuple[tuple[str, str], ...] = ()

    def listar_clientes(self, cadastrados):
        clientes = {cliente.casefold(): cliente for cliente in cadastrados}
        for cliente in (*self.clientes, self.cliente_sla):
            if cliente:
                clientes.setdefault(cliente.casefold(), cliente)
        return tuple(clientes.values())

    def tem_perfil_sla(self, cliente):
        return bool(self.cliente_sla) and cliente.casefold() == self.cliente_sla.casefold()


def carregar(arquivo):
    try:
        with arquivo.open("rb") as fonte:
            conteudo = fonte.read(65_537)
    except FileNotFoundError:
        return ConfiguracaoLocal()
    if len(conteudo) > 65_536:
        raise ValueError("O arquivo de configuração de clientes excede 64 KiB.")
    try:
        dados = json.loads(conteudo)
    except (UnicodeError, RecursionError, ValueError) as erro:
        raise ValueError("O arquivo de configuração de clientes não contém JSON válido.") from erro
    if not isinstance(dados, dict) or not isinstance(dados.get("clientes", []), list):
        raise ValueError("Informe os clientes em uma lista.")
    clientes = tuple(normalizar_cliente(cliente) for cliente in dados.get("clientes", []))
    perfil = dados.get("sla", {})
    if not isinstance(perfil, dict) or not isinstance(perfil.get("criticidades", {}), dict):
        raise ValueError("O perfil de SLA e as criticidades devem ser objetos JSON.")
    cliente_sla = normalizar_cliente(perfil.get("cliente", ""))
    criticidades = []
    for codigo, rotulo in perfil.get("criticidades", {}).items():
        validar_codigo(codigo)
        if (not codigo or not cliente_sla or not isinstance(rotulo, str)
                or not rotulo.strip() or not rotulo.isprintable() or len(rotulo) > 160):
            raise ValueError("Informe o cliente do SLA e rótulos válidos para as criticidades.")
        criticidades.append((codigo, rotulo))
    return ConfiguracaoLocal(clientes, cliente_sla, tuple(criticidades))
