import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from interface_tempo import campo_texto
from sla import DadosSLA, normalizar_cliente, validar_sla
from tempo import formatar_horario, ler_horario


class CamposSLA:
    def __init__(self, campos, clientes, card, configuracao):
        self.configuracao = configuracao
        self.cliente_original = card.cliente if card else ""
        criticidade = card.criticidade_sla if card else ""
        self.sla_existente = bool(card and (criticidade or card.inicio_sla or card.vencimento_sla))
        self.clientes = clientes
        seletor = Gtk.ComboBoxText.new_with_entry()
        for cliente in clientes:
            seletor.append_text(cliente)
        self.entrada = seletor.get_child()
        self.entrada.set_placeholder_text("Selecione ou digite um cliente")
        self.entrada.set_text(self.cliente_original)
        campos.pack_start(Gtk.Label(label="Cliente (opcional)", xalign=0, mnemonic_widget=self.entrada),
                          False, False, 0)
        campos.pack_start(seletor, False, False, 0)

        self.campos_sla = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, no_show_all=True)
        if self.configuracao.criticidades:
            self.criticidade = Gtk.ComboBoxText()
            self.criticidade.append("sem", "Sem criticidade")
            for codigo, rotulo in self.configuracao.criticidades:
                self.criticidade.append(f"nivel:{codigo}", rotulo)
            if criticidade and not self.criticidade.set_active_id(f"nivel:{criticidade}"):
                self.criticidade.append(f"nivel:{criticidade}", criticidade)
            self.criticidade.set_active_id(f"nivel:{criticidade}" if criticidade else "sem")
            self.campos_sla.pack_start(Gtk.Label(label="Criticidade do SLA", xalign=0, mnemonic_widget=self.criticidade),
                                       False, False, 0)
            self.campos_sla.pack_start(self.criticidade, False, False, 0)
        else:
            self.criticidade = campo_texto(self.campos_sla, "Criticidade do SLA (opcional)", criticidade)
        self.inicio = campo_texto(self.campos_sla, "Início do SLA (opcional)",
                                  formatar_horario(card.inicio_sla) if card and card.inicio_sla else "",
                                  "DD/MM/AAAA HH:MM")
        self.vencimento = campo_texto(self.campos_sla, "Vencimento do SLA (informado manualmente)",
                                      formatar_horario(card.vencimento_sla) if card and card.vencimento_sla else "",
                                      "DD/MM/AAAA HH:MM")
        for widget in self.campos_sla.get_children():
            widget.show()
        campos.pack_start(self.campos_sla, False, False, 0)
        self.entrada.connect("changed", self.atualizar_visibilidade)
        self.atualizar_visibilidade(self.entrada)

    def exibir_sla(self, cliente):
        return bool(cliente) and (
            not self.configuracao.cliente_sla
            or self.configuracao.tem_perfil_sla(cliente)
            or (self.sla_existente and cliente.casefold() == self.cliente_original.casefold())
        )

    def atualizar_visibilidade(self, entrada):
        self.campos_sla.set_visible(self.exibir_sla(" ".join(entrada.get_text().split())))

    def ler(self):
        cliente = normalizar_cliente(self.entrada.get_text())
        cliente = next((nome for nome in self.clientes if nome.casefold() == cliente.casefold()), cliente)
        if not self.exibir_sla(cliente):
            return DadosSLA(cliente)
        inicio, vencimento = self.inicio.get_text().strip(), self.vencimento.get_text().strip()
        if isinstance(self.criticidade, Gtk.Entry):
            criticidade = self.criticidade.get_text().strip()
        else:
            escolha = self.criticidade.get_active_id() or ""
            criticidade = escolha.removeprefix("nivel:") if escolha.startswith("nivel:") else ""
        try:
            dados = DadosSLA(
                cliente, criticidade,
                ler_horario(inicio) if inicio else None,
                ler_horario(vencimento) if vencimento else None,
            )
        except ValueError as erro:
            raise ValueError("Informe os horários no formato DD/MM/AAAA HH:MM.") from erro
        return validar_sla(dados)
