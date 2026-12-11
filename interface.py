from collections import Counter
from colorsys import hls_to_rgb
from datetime import date
from pathlib import Path
import sqlite3

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

import backup
from config_local import ConfiguracaoLocal
from interface_sla import CamposSLA
from interface_tempo import configurar_jornada, mostrar_historico
from tempo import AGUARDANDO, agora, duracao_texto, formatar_horario, minutos_corridos
from redmine import STATUS_REDMINE, dados_do_chamado, link_do_chamado, numero_do_card
from relatorio import exportar_chamados
from repositorio import ChamadoDuplicado
from sla import ordem_sla
from tarefas import PRIORIDADES, ler_data, situacao_prazo

FILTROS_PRAZO = ("Todos os prazos", "Vence hoje", "Atrasados")
OPCOES_STATUS_REDMINE = ("Todos os status do Redmine", "Sem status do Redmine", *STATUS_REDMINE)


CORES_STATUS_REDMINE = {
    "Novo": ("novo", "#475569"),
    "Em Andamento": ("andamento", "#1D4ED8"),
    "Pausado": ("pausado", "#A7440D"),
    "Aguardando Informação": ("aguardando", "#805B0B"),
    "Retornando Informação": ("retornando", "#6B3BB0"),
    "Rejeitado": ("rejeitado", "#A12437"),
    "Pronto para Homologação": ("pronto-homologacao", "#A02A70"),
    "Homologado": ("homologado", "#52691F"),
    "Concluído/Em Produção": ("producao", "#155E75"),
    "Validado": ("validado", "#047357"),
}

PALETA_CLIENTES = (
    "#0B646A", "#70429A", "#9A4316", "#36588A", "#8E305C",
    "#4A6225", "#A12F40", "#695127", "#3D5281", "#42635A",
)


def cor_cliente(indice):
    if indice < len(PALETA_CLIENTES):
        return PALETA_CLIENTES[indice]
    matiz = (indice * 0.61803398875) % 1
    rgb = hls_to_rgb(matiz, 0.26, 0.65)
    return "#" + "".join(f"{round(canal * 255):02X}" for canal in rgb)


CSS_ETIQUETAS = """
.card-etiqueta {
    border-radius: 5px;
    padding: 2px 6px;
    font-size: 0.9em;
    font-weight: bold;
    background-color: alpha(currentColor, 0.10);
}
.card-atrasado { color: @error_color; }
.card-hoje { color: @warning_color; }
.card-antecipado { color: @theme_selected_bg_color; }
.status-sem-classificacao { color: #FFFFFF; background-color: #4B5563; }
.etiqueta-contagem { padding: 4px 9px; }
""" + "".join(
    f".status-redmine-{classe} {{ color: #FFFFFF; background-color: {cor}; }}\n"
    for classe, cor in CORES_STATUS_REDMINE.values()
)


class Janela(Gtk.ApplicationWindow):
    def __init__(self, aplicativo, tarefas, configuracao=ConfiguracaoLocal()):
        super().__init__(application=aplicativo, title="Tarefas por prioridade")
        self.tarefas = tarefas
        self.configuracao = configuracao
        self.codigos_sla = tuple(codigo for codigo, _ in configuracao.criticidades)
        self.concluidas_expandidas = False
        self.resumos_tempo = []
        self.resumos_sla = []
        self.opcoes_cliente = None
        self.indices_cliente = {}
        self.estilo_etiquetas = Gtk.CssProvider()
        self.estilo_etiquetas.load_from_data(CSS_ETIQUETAS.encode("utf-8"))
        self.set_default_size(680, 460)

        cabecalho = Gtk.HeaderBar(title="Tarefas por prioridade", show_close_button=True)
        self.set_titlebar(cabecalho)
        adicionar = Gtk.Button(label="Novo card")
        adicionar.get_style_context().add_class("suggested-action")
        adicionar.connect("clicked", lambda _: self.editar())
        cabecalho.pack_end(adicionar)
        exportar = Gtk.Button(label="Exportar chamados")
        exportar.connect("clicked", self.exportar_relatorio)
        cabecalho.pack_end(exportar)
        backup = Gtk.MenuButton(label="Backup")
        menu = Gtk.Menu()
        for rotulo, restaurar in (("Salvar backup…", False), ("Restaurar backup…", True)):
            item = Gtk.MenuItem(label=rotulo)
            item.connect("activate", self.gerenciar_backup, restaurar)
            menu.append(item)
        menu.show_all()
        backup.set_popup(menu)
        cabecalho.pack_start(backup)
        jornada = Gtk.Button(label="Jornada")
        jornada.connect("clicked", lambda _: configurar_jornada(self))
        cabecalho.pack_start(jornada)

        painel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=16)
        self.add(painel)
        self.busca = Gtk.SearchEntry(placeholder_text="Buscar por título, descrição ou chamado")
        self.busca.get_accessible().set_name("Buscar por título, descrição ou chamado")
        self.busca.connect("search-changed", self.atualizar)
        painel.pack_start(self.busca, False, False, 0)
        filtros = Gtk.Box(spacing=8)
        painel.pack_start(filtros, False, False, 0)
        self.status = self.combo(("Todas", "Pendentes", "Concluídas"))
        self.prioridade = self.combo(("Todas as prioridades", *PRIORIDADES))
        self.prazo = self.combo(FILTROS_PRAZO)
        for filtro in (self.status, self.prioridade, self.prazo):
            filtros.pack_start(filtro, False, False, 0)
            filtro.connect("changed", self.atualizar)

        self.filtro_redmine = self.combo(OPCOES_STATUS_REDMINE)
        self.filtro_redmine.get_accessible().set_name("Filtrar por status do Redmine")
        self.evento_redmine = self.filtro_redmine.connect("changed", self.atualizar)
        filtros_cliente = Gtk.Box(spacing=8)
        painel.pack_start(filtros_cliente, False, False, 0)
        filtros_cliente.pack_start(self.filtro_redmine, True, True, 0)
        self.filtro_cliente = Gtk.ComboBoxText()
        self.filtro_cliente.get_accessible().set_name("Filtrar por cliente")
        self.evento_cliente = self.filtro_cliente.connect("changed", self.atualizar)
        filtros_cliente.pack_start(self.filtro_cliente, True, True, 0)
        nome_visao = f"SLA {configuracao.cliente_sla}" if configuracao.cliente_sla else "SLA"
        self.visao_sla = Gtk.ToggleButton(label=nome_visao)
        self.visao_sla.connect("toggled", self.alternar_visao_sla)
        filtros_cliente.pack_start(self.visao_sla, False, False, 0)

        secao_status = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        titulo_status = Gtk.Label(label="Cards por status", xalign=0)
        secao_status.pack_start(titulo_status, False, False, 0)
        self.resumo_status = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE,
                                        homogeneous=True, row_spacing=4, column_spacing=6,
                                        max_children_per_line=len(STATUS_REDMINE) + 1)
        secao_status.pack_start(self.resumo_status, False, False, 0)
        painel.pack_start(secao_status, False, False, 0)

        rolagem = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        painel.pack_start(rolagem, True, True, 0)
        self.lista = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rolagem.add(self.lista)
        vazio = Gtk.Label(label="Nenhum card nesta visualização.", margin=24)
        self.lista.set_placeholder(vazio)
        self.contagem = Gtk.Label(xalign=0)
        painel.pack_end(self.contagem, False, False, 0)
        self.atualizar()
        atualizador = GLib.timeout_add_seconds(15, self.atualizar_tempo)
        self.connect("destroy", lambda _: GLib.source_remove(atualizador))

    @staticmethod
    def combo(opcoes, indice=0):
        combo = Gtk.ComboBoxText()
        for opcao in opcoes:
            combo.append_text(opcao)
        combo.set_active(indice)
        return combo

    def alternar_visao_sla(self, botao):
        ativa = botao.get_active()
        self.status.set_sensitive(not ativa)
        self.filtro_cliente.set_sensitive(not ativa)
        self.atualizar()

    def card_na_visao_sla(self, card):
        if self.configuracao.cliente_sla:
            return self.configuracao.tem_perfil_sla(card.cliente)
        return bool(card.criticidade_sla or card.inicio_sla or card.vencimento_sla)

    def atualizar_clientes(self):
        clientes = self.configuracao.listar_clientes(self.tarefas.listar_clientes())
        if clientes == self.opcoes_cliente:
            return
        self.opcoes_cliente = clientes
        for cliente in clientes:
            chave = cliente.casefold()
            self.indices_cliente.setdefault(chave, len(self.indices_cliente))
        estilos_clientes = "".join(
            f".cliente-{indice} {{ color: #FFFFFF; background-color: {cor_cliente(indice)}; }}\n"
            for indice in self.indices_cliente.values()
        )
        self.estilo_etiquetas.load_from_data((CSS_ETIQUETAS + estilos_clientes).encode("utf-8"))
        filtro = self.filtro_cliente
        atual = filtro.get_active_id()
        filtro.handler_block(self.evento_cliente)
        try:
            filtro.remove_all()
            filtro.append("todos", "Todos os clientes")
            filtro.append("sem", "Sem cliente")
            for cliente in clientes:
                filtro.append(f"cliente:{cliente}", cliente)
            if not atual or not filtro.set_active_id(atual):
                filtro.set_active_id("todos")
        finally:
            filtro.handler_unblock(self.evento_cliente)

    def atualizar(self, *_):
        for linha in self.lista.get_children():
            self.lista.remove(linha)
        self.atualizar_clientes()
        tarefas = self.tarefas.listar()
        visao_sla = self.visao_sla.get_active()
        cards = tarefas
        if visao_sla:
            cards = sorted(
                (card for card in tarefas if not card.concluida and self.card_na_visao_sla(card)),
                key=lambda card: ordem_sla(card, self.codigos_sla),
            )
        filtro_cliente = self.filtro_cliente.get_active_id() if not visao_sla else "todos"
        historico = {}
        for periodo in self.tarefas.historico.listar():
            historico.setdefault(periodo.tarefa_id, []).append(periodo)
        self.resumos_tempo.clear()
        self.resumos_sla.clear()
        status = self.status.get_active() if not visao_sla else 0
        filtro = self.prioridade.get_active()
        busca = self.busca.get_text().strip().casefold()
        busca_numero = busca.removeprefix("#")
        filtro_prazo = self.prazo.get_active()
        filtro_redmine = self.filtro_redmine.get_active()
        hoje = date.today().isoformat()
        concluidas = []
        contagem_status = Counter()
        for tarefa in cards:
            cliente_id = f"cliente:{tarefa.cliente}" if tarefa.cliente else "sem"
            if filtro_cliente not in ("todos", cliente_id):
                continue
            id_tarefa, titulo, prioridade, concluida, descricao, data_criacao, prazo, motivo, numero, link, status_redmine = tarefa[:11]
            if status and concluida != status - 1:
                continue
            if filtro and prioridade != filtro - 1:
                continue
            situacao = situacao_prazo(prazo, concluida, hoje)
            if filtro_prazo and filtro_prazo != situacao:
                continue
            if (busca and busca not in titulo.casefold() and busca not in descricao.casefold()
                    and not (busca_numero and busca_numero in numero)):
                continue
            contagem_status[status_redmine] += 1
            if filtro_redmine and status_redmine != ("", *STATUS_REDMINE)[filtro_redmine - 1]:
                continue
            card = Gtk.Frame(margin_bottom=6)
            conteudo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=8)
            card.add(conteudo)
            linha = Gtk.Box(spacing=8)
            conteudo.pack_start(linha, False, False, 0)
            concluir = Gtk.CheckButton(active=bool(concluida))
            concluir.set_tooltip_text("Marcar tarefa como concluída")
            concluir.get_accessible().set_name(f"Conclusão de {titulo}")
            concluir.connect("toggled", self.alternar, id_tarefa)
            linha.pack_start(concluir, False, False, 0)
            nome = Gtk.Label(
                label=titulo, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                max_width_chars=36, selectable=True
            )
            estilo = Pango.AttrList()
            estilo.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
            nome.set_attributes(estilo)
            linha.pack_start(nome, False, True, 0)
            if status_redmine:
                cor = CORES_STATUS_REDMINE.get(status_redmine)
                classe = f"status-redmine-{cor[0]}" if cor else None
                linha.pack_start(self.etiqueta(status_redmine, classe), False, False, 0)
            if not concluida and motivo is not None:
                linha.pack_start(self.etiqueta("Na frente", "card-antecipado"), False, False, 0)
            acoes = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
            linha.pack_end(acoes, False, False, 0)
            editar = self.botao_acao("document-edit-symbolic", "Editar")
            editar.connect("clicked", self.abrir_edicao, tarefa)
            acoes.pack_start(editar, False, False, 0)
            numero = numero_do_card(titulo, numero, link)
            if numero:
                abrir = self.botao_acao("external-link-symbolic", "Abrir no Redmine")
                abrir.connect("clicked", self.abrir_chamado, numero)
                acoes.pack_start(abrir, False, False, 0)
            if not concluida:
                self.adicionar_acao_antecipacao(acoes, id_tarefa, motivo)
            prioridade_card = self.combo(PRIORIDADES, prioridade)
            prioridade_card.set_valign(Gtk.Align.CENTER)
            prioridade_card.set_tooltip_text("Alterar prioridade")
            prioridade_card.get_accessible().set_name(f"Prioridade de {titulo}")
            prioridade_card.connect("changed", self.alterar_prioridade, id_tarefa)
            linha.pack_end(prioridade_card, False, False, 0)
            linha.pack_end(Gtk.Label(label="Prioridade", valign=Gtk.Align.CENTER), False, False, 0)
            if tarefa.cliente:
                indice = self.indices_cliente.get(tarefa.cliente.casefold())
                classe = f"cliente-{indice}" if indice is not None else None
                cliente = self.etiqueta(tarefa.cliente, classe)
                cliente.set_max_width_chars(16)
                cliente.set_tooltip_text(f"Cliente: {tarefa.cliente}")
                linha.pack_end(cliente, False, False, 0)
            if situacao:
                rotulo, estilo_prazo = ("Vence hoje", "card-hoje") if situacao == 1 else ("Atrasado", "card-atrasado")
                etiqueta_prazo = self.etiqueta(rotulo, estilo_prazo)
                etiqueta_prazo.set_halign(Gtk.Align.START)
                conteudo.pack_start(etiqueta_prazo, False, False, 0)
            if descricao:
                self.adicionar_descricao(conteudo, descricao)
            criacao = date.fromisoformat(data_criacao).strftime("%d/%m/%Y") if data_criacao else "não registrada"
            dados = [f"Criação: {criacao}"]
            if prazo is not None:
                vencimento = date.fromisoformat(prazo).strftime("%d/%m/%Y")
                dados.append(f"Prazo: {vencimento}")
            if numero:
                dados.append(f"Chamado #{numero}")
            if tarefa.criticidade_sla:
                dados.append(f"Criticidade {tarefa.criticidade_sla}")
            if not concluida and motivo:
                dados.append(f"Motivo: {motivo}")
            detalhes = Gtk.Label(label="  ·  ".join(dados), xalign=0, wrap=True,
                                 wrap_mode=Pango.WrapMode.WORD_CHAR)
            detalhes.get_style_context().add_class("dim-label")
            conteudo.pack_start(detalhes, False, False, 0)
            if tarefa.vencimento_sla or visao_sla:
                sla = Gtk.Label(xalign=0, wrap=True)
                conteudo.pack_start(sla, False, False, 0)
                self.resumos_sla.append((sla, tarefa))
            self.adicionar_tempo(conteudo, tarefa, historico.get(tarefa.id, ()))
            if concluida and status == 0:
                concluidas.append(card)
            else:
                self.lista.add(card)
        if concluidas:
            secao = Gtk.Expander(label=f"Concluídas ({len(concluidas)})", spacing=6)
            secao.set_expanded(self.concluidas_expandidas)
            secao.connect("notify::expanded", self.guardar_estado_concluidas)
            grupo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            for card in concluidas:
                grupo.pack_start(card, False, False, 0)
            secao.add(grupo)
            self.lista.add(secao)
        self.atualizar_contagem_status(contagem_status)
        pendentes = sum(not tarefa.concluida for tarefa in tarefas)
        self.contagem.set_text(f"Pendentes: {pendentes}  ·  Concluídas: {len(tarefas) - pendentes}")
        self.atualizar_tempo()
        self.lista.show_all()

    def atualizar_contagem_status(self, contagem):
        quantidades = (sum(contagem.values()), contagem[""], *(contagem[s] for s in STATUS_REDMINE))
        seletor = self.filtro_redmine
        seletor.handler_block(self.evento_redmine)
        try:
            for linha, rotulo, total in zip(seletor.get_model(), OPCOES_STATUS_REDMINE, quantidades):
                texto = f"{rotulo} ({total})"
                if linha[0] != texto:
                    linha[0] = texto
        finally:
            seletor.handler_unblock(self.evento_redmine)

        for item in self.resumo_status.get_children():
            self.resumo_status.remove(item)
        for status in ("", *STATUS_REDMINE):
            total = contagem[status]
            rotulo = status or "Sem status"
            classe = f"status-redmine-{CORES_STATUS_REDMINE[status][0]}" if status else "status-sem-classificacao"
            etiqueta = self.etiqueta(f"{rotulo} · {total}", classe)
            etiqueta.set_halign(Gtk.Align.FILL)
            etiqueta.set_valign(Gtk.Align.FILL)
            etiqueta.set_justify(Gtk.Justification.CENTER)
            etiqueta.get_style_context().add_class("etiqueta-contagem")
            self.resumo_status.add(etiqueta)
        self.resumo_status.show_all()

    def adicionar_tempo(self, conteudo, card, periodos):
        linha = Gtk.Box(spacing=4)
        resumo = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        linha.pack_start(resumo, True, True, 0)
        self.resumos_tempo.append((resumo, periodos))
        if not card.concluida:
            ativo = any(p.tipo == "trabalho" and p.fim is None for p in periodos)
            icone, rotulo = ("media-playback-pause-symbolic", "Pausar cronômetro") if ativo else (
                "media-playback-start-symbolic", "Iniciar cronômetro")
            iniciar = self.botao_acao(icone, rotulo)
            iniciar.connect("clicked", lambda _: self.salvar(self.tarefas.historico.alternar_trabalho, card.id))
            linha.pack_start(iniciar, False, False, 0)
        historico = self.botao_acao("document-open-recent-symbolic", "Histórico de tempo")
        historico.connect("clicked", lambda _: mostrar_historico(self, card))
        linha.pack_start(historico, False, False, 0)
        conteudo.pack_start(linha, False, False, 0)

    def atualizar_tempo(self):
        instante = agora()
        for rotulo, card in self.resumos_sla:
            if card.vencimento_sla:
                texto = f"SLA: {formatar_horario(card.vencimento_sla)}"
                if not card.concluida and card.vencimento_sla <= instante:
                    texto += " · Vencido"
            else:
                texto = "SLA sem vencimento informado"
            rotulo.set_text(texto)
        for rotulo, periodos in self.resumos_tempo:
            trabalho = [p for p in periodos if p.tipo == "trabalho"]
            minutos = sum(minutos_corridos(p.inicio, p.fim or instante) for p in trabalho)
            resumo = f"{duracao_texto(minutos)} trabalhados"
            if any(p.fim is None for p in trabalho):
                resumo += " · Cronômetro ativo"
            espera = next((p for p in periodos if p.status == AGUARDANDO and p.fim is None), None)
            if espera:
                resumo += f" · Aguardando {espera.pessoa}" if espera.pessoa else " · Aguardando informação"
            rotulo.set_text(resumo)
        return GLib.SOURCE_CONTINUE

    def guardar_estado_concluidas(self, secao, _propriedade):
        self.concluidas_expandidas = secao.get_expanded()

    def etiqueta(self, rotulo, classe=None):
        etiqueta = Gtk.Label(label=rotulo, valign=Gtk.Align.CENTER, wrap=True,
                             wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=24)
        estilo = etiqueta.get_style_context()
        estilo.add_provider(self.estilo_etiquetas, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        estilo.add_class("card-etiqueta")
        if classe:
            estilo.add_class(classe)
        return etiqueta

    @staticmethod
    def adicionar_descricao(conteudo, descricao):
        texto = Gtk.Label(label=descricao, xalign=0, wrap=True,
                          wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=60,
                          selectable=True, lines=2, ellipsize=Pango.EllipsizeMode.END)
        ver_mais = Gtk.Button(label="Ver mais", halign=Gtk.Align.START,
                              relief=Gtk.ReliefStyle.NONE, no_show_all=True)
        ver_mais.get_style_context().add_class("flat")

        def descricao_truncada():
            return texto.get_ellipsize() == Pango.EllipsizeMode.NONE or texto.get_layout().is_ellipsized()

        def atualizar_acao():
            if ver_mais.get_parent() is not None:
                ver_mais.set_visible(descricao_truncada())
            return GLib.SOURCE_REMOVE

        def ajustar_acao(_rotulo, _alocacao):
            if ver_mais.get_visible() != descricao_truncada():
                GLib.idle_add(atualizar_acao)

        def alternar(botao):
            expandir = texto.get_ellipsize() != Pango.EllipsizeMode.NONE
            texto.set_lines(-1 if expandir else 2)
            texto.set_ellipsize(Pango.EllipsizeMode.NONE if expandir else Pango.EllipsizeMode.END)
            botao.set_label("Ver menos" if expandir else "Ver mais")

        texto.connect("size-allocate", ajustar_acao)
        ver_mais.connect("clicked", alternar)
        conteudo.pack_start(texto, False, False, 0)
        conteudo.pack_start(ver_mais, False, False, 0)

    def abrir_chamado(self, _botao, numero):
        try:
            link = link_do_chamado(numero)
            Gtk.show_uri_on_window(self, link, Gtk.get_current_event_time())
        except (GLib.Error, ValueError) as erro:
            self.avisar("Falha ao abrir o chamado.", str(erro), Gtk.MessageType.ERROR)

    @staticmethod
    def botao_acao(icone, rotulo):
        botao = Gtk.Button.new_from_icon_name(icone, Gtk.IconSize.BUTTON)
        botao.set_relief(Gtk.ReliefStyle.NONE)
        botao.set_tooltip_text(rotulo)
        botao.get_accessible().set_name(rotulo)
        return botao

    def adicionar_acao_antecipacao(self, acoes, id_tarefa, motivo):
        if motivo is None:
            acao = self.botao_acao("go-up-symbolic", "Passar na frente")
            acao.connect("clicked", self.antecipar, id_tarefa)
        else:
            acao = self.botao_acao("edit-undo-symbolic", "Voltar à ordem por prioridade")
            acao.connect("clicked", self.desfazer_antecipacao, id_tarefa)
        acoes.pack_start(acao, False, False, 0)

    def antecipar(self, _botao, id_tarefa):
        dialogo = Gtk.Dialog(title="Passar na frente", transient_for=self, modal=True, default_width=390)
        dialogo.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialogo.add_button("Passar na frente", Gtk.ResponseType.OK)
        dialogo.set_default_response(Gtk.ResponseType.OK)
        campos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=16)
        entrada = Gtk.Entry(text="Solicitado pela liderança", activates_default=True)
        campos.pack_start(Gtk.Label(label="Motivo (opcional)", xalign=0, mnemonic_widget=entrada),
                          False, False, 0)
        campos.pack_start(entrada, False, False, 0)
        dialogo.get_content_area().add(campos)
        campos.show_all()
        entrada.grab_focus()
        entrada.select_region(0, -1)
        resposta = dialogo.run()
        motivo = entrada.get_text().strip()
        dialogo.destroy()
        if resposta == Gtk.ResponseType.OK:
            self.salvar(self.tarefas.antecipar, id_tarefa, motivo)

    def desfazer_antecipacao(self, _botao, id_tarefa):
        self.salvar(self.tarefas.desfazer_antecipacao, id_tarefa)

    def avisar(self, mensagem, detalhes, tipo, pai=None):
        aviso = Gtk.MessageDialog(
            transient_for=pai or self, modal=True, message_type=tipo,
            buttons=Gtk.ButtonsType.CLOSE, text=mensagem
        )
        aviso.format_secondary_text(detalhes)
        aviso.run()
        aviso.destroy()

    def exportar_relatorio(self, _botao):
        seletor = Gtk.FileChooserDialog(
            title="Exportar chamados atuais", transient_for=self, modal=True, action=Gtk.FileChooserAction.SAVE
        )
        seletor.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        seletor.add_button("Salvar", Gtk.ResponseType.OK)
        seletor.set_local_only(True)
        seletor.set_do_overwrite_confirmation(True)
        seletor.set_current_name(f"chamados-atuais-{date.today().isoformat()}.txt")
        resposta = seletor.run()
        caminho = seletor.get_filename()
        seletor.destroy()
        if resposta != Gtk.ResponseType.OK or not caminho:
            return
        try:
            total = exportar_chamados(self.tarefas, Path(caminho))
        except (OSError, ValueError, sqlite3.Error) as erro:
            self.avisar("Falha ao exportar os chamados.", str(erro), Gtk.MessageType.ERROR)
        else:
            mensagem = "1 chamado exportado." if total == 1 else f"{total} chamados exportados."
            self.avisar(mensagem, caminho, Gtk.MessageType.INFO)

    def gerenciar_backup(self, _item, restaurar):
        acao = Gtk.FileChooserAction.OPEN if restaurar else Gtk.FileChooserAction.SAVE
        titulo = "Restaurar backup" if restaurar else "Salvar backup"
        seletor = Gtk.FileChooserDialog(
            title=titulo, transient_for=self, modal=True, action=acao
        )
        seletor.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        seletor.add_button("Abrir" if restaurar else "Salvar", Gtk.ResponseType.OK)
        seletor.set_local_only(True)
        if not restaurar:
            seletor.set_current_name(f"todo-prioridades-{date.today().isoformat()}.json")
            seletor.set_do_overwrite_confirmation(True)
        resposta = seletor.run()
        caminho = seletor.get_filename()
        seletor.destroy()
        if resposta != Gtk.ResponseType.OK or not caminho:
            return

        if restaurar:
            confirmacao = Gtk.MessageDialog(
                transient_for=self, modal=True, message_type=Gtk.MessageType.WARNING,
                buttons=Gtk.ButtonsType.CANCEL, text="Substituir os cards atuais?"
            )
            confirmacao.format_secondary_text(
                "A restauração substitui todos os cards atuais pelos cards do backup."
            )
            botao = confirmacao.add_button("Substituir cards", Gtk.ResponseType.OK)
            botao.get_style_context().add_class("destructive-action")
            confirmacao.set_default_response(Gtk.ResponseType.CANCEL)
            resposta = confirmacao.run()
            confirmacao.destroy()
            if resposta != Gtk.ResponseType.OK:
                return

        try:
            if restaurar:
                backup.restaurar(self.tarefas, Path(caminho))
                self.atualizar()
            else:
                backup.exportar(self.tarefas, Path(caminho))
        except (OSError, ValueError, sqlite3.Error) as erro:
            self.avisar(f"Falha ao {titulo.lower()}.", str(erro), Gtk.MessageType.ERROR)
        else:
            mensagem = "Backup restaurado." if restaurar else "Backup salvo."
            self.avisar(mensagem, caminho, Gtk.MessageType.INFO)

    def salvar(self, operacao, *argumentos, pai=None):
        try:
            operacao(*argumentos)
        except ChamadoDuplicado as erro:
            self.avisar("Chamado duplicado", str(erro), Gtk.MessageType.WARNING, pai=pai)
            return False
        except ValueError as erro:
            self.avisar("Dados do card inválidos.", str(erro), Gtk.MessageType.WARNING, pai=pai)
            return False
        except sqlite3.Error as erro:
            self.avisar("Falha ao salvar a alteração.", str(erro), Gtk.MessageType.ERROR, pai=pai)
            self.atualizar()
            return False
        self.atualizar()
        return True

    def alterar_prioridade(self, combo, id_tarefa):
        self.salvar(self.tarefas.alterar_prioridade, id_tarefa, combo.get_active())

    def alternar(self, botao, id_tarefa):
        self.salvar(self.tarefas.alterar_conclusao, id_tarefa, botao.get_active())

    def abrir_edicao(self, _botao, tarefa):
        self.editar(tarefa)

    def editar(self, tarefa=None):
        hoje = date.today()
        if tarefa is None:
            id_tarefa, titulo, prioridade, descricao, prazo, numero, link, status_redmine = None, "", 1, "", None, "", "", ""
            data_criacao = hoje
        else:
            data_criacao = date.fromisoformat(tarefa.data_criacao) if tarefa.data_criacao else None
            id_tarefa, titulo, prioridade = tarefa.id, tarefa.titulo, tarefa.prioridade
            descricao, prazo = tarefa.descricao, tarefa.prazo
            numero, link, status_redmine = tarefa.numero_chamado, tarefa.link_chamado, tarefa.status_redmine
        dialogo = Gtk.Dialog(
            title="Editar card" if tarefa else "Novo card",
            transient_for=self, modal=True, default_width=430, default_height=620
        )
        dialogo.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        salvar = dialogo.add_button("Salvar", Gtk.ResponseType.OK)
        salvar.get_style_context().add_class("suggested-action")
        if tarefa:
            excluir = dialogo.add_button("Excluir", Gtk.ResponseType.REJECT)
            excluir.get_style_context().add_class("destructive-action")
        dialogo.set_default_response(Gtk.ResponseType.OK)
        campos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=16)
        entrada = Gtk.Entry(text=titulo, activates_default=True, max_length=180)
        entrada.set_placeholder_text("Título do afazer ou número do chamado")
        rotulo = Gtk.Label(label="Título", xalign=0, mnemonic_widget=entrada)
        campos.pack_start(rotulo, False, False, 0)
        campos.pack_start(entrada, False, False, 0)
        texto = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        buffer = texto.get_buffer()
        buffer.set_text(descricao)
        campos.pack_start(Gtk.Label(label="Descrição", xalign=0, mnemonic_widget=texto),
                          False, False, 0)
        rolagem = Gtk.ScrolledWindow(min_content_height=110, shadow_type=Gtk.ShadowType.IN)
        rolagem.add(texto)
        campos.pack_start(rolagem, True, True, 0)
        escolha = self.combo(PRIORIDADES, prioridade)
        campos.pack_start(Gtk.Label(label="Prioridade (1 é a mais alta)", xalign=0, mnemonic_widget=escolha),
                          False, False, 0)
        campos.pack_start(escolha, False, False, 0)
        entrada_criacao = Gtk.Entry(placeholder_text="DD/MM/AAAA", activates_default=True)
        if data_criacao is not None:
            entrada_criacao.set_text(f"{data_criacao.day:02d}/{data_criacao.month:02d}/{data_criacao.year:04d}")
        campos.pack_start(Gtk.Label(label="Data de criação", xalign=0, mnemonic_widget=entrada_criacao),
                          False, False, 0)
        campos.pack_start(entrada_criacao, False, False, 0)
        entrada_prazo = Gtk.Entry(placeholder_text="DD/MM/AAAA" if tarefa else "Hoje para afazeres sem chamado",
                                 activates_default=True)
        if prazo is not None:
            entrada_prazo.set_text(date.fromisoformat(prazo).strftime("%d/%m/%Y"))
        campos.pack_start(Gtk.Label(label="Prazo (opcional)", xalign=0, mnemonic_widget=entrada_prazo),
                          False, False, 0)
        campos.pack_start(entrada_prazo, False, False, 0)
        entrada_numero = Gtk.Entry(text=numero, activates_default=True, input_purpose=Gtk.InputPurpose.DIGITS)
        campos.pack_start(Gtk.Label(label="Número do chamado (opcional)", xalign=0, mnemonic_widget=entrada_numero),
                          False, False, 0)
        campos.pack_start(entrada_numero, False, False, 0)
        campos_sla = CamposSLA(campos, self.opcoes_cliente, tarefa, self.configuracao)
        status_card = self.combo(("Sem status do Redmine", *STATUS_REDMINE),
                                 ("", *STATUS_REDMINE).index(status_redmine))
        campos.pack_start(Gtk.Label(label="Status do Redmine", xalign=0, mnemonic_widget=status_card),
                          False, False, 0)
        campos.pack_start(status_card, False, False, 0)
        campo_espera = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, no_show_all=True)
        pessoa = Gtk.Entry(activates_default=True, max_length=180)
        campo_espera.pack_start(Gtk.Label(label="Aguardando informação de (opcional)",
                                          xalign=0, mnemonic_widget=pessoa), False, False, 0)
        campo_espera.pack_start(pessoa, False, False, 0)
        for widget in campo_espera.get_children():
            widget.show()
        campos.pack_start(campo_espera, False, False, 0)
        status_anterior = status_redmine
        status_card.connect("changed", lambda combo: campo_espera.set_visible(
            combo.get_active_text() == AGUARDANDO and status_anterior != AGUARDANDO
            and (tarefa is None or not tarefa.concluida)
        ))
        salvar.set_sensitive(bool(titulo.strip()))
        entrada.connect("changed", lambda campo: salvar.set_sensitive(bool(campo.get_text().strip())))
        formulario = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        formulario.add(campos)
        dialogo.get_content_area().pack_start(formulario, True, True, 0)
        formulario.show_all()
        entrada.grab_focus()
        while True:
            resposta = dialogo.run()
            titulo = entrada.get_text().strip()
            if resposta != Gtk.ResponseType.OK:
                break
            try:
                numero, link_salvo = dados_do_chamado(titulo, entrada_numero.get_text(), link)
            except ValueError as erro:
                self.avisar("Dados do chamado inválidos.", str(erro), Gtk.MessageType.ERROR)
                continue
            try:
                criacao = ler_data(entrada_criacao.get_text().strip(), hoje.isoformat() if id_tarefa is None else None)
            except ValueError:
                self.avisar("Data de criação inválida.", "Informe uma data no formato DD/MM/AAAA.",
                            Gtk.MessageType.ERROR, pai=dialogo)
                entrada_criacao.grab_focus()
                continue
            valor = entrada_prazo.get_text().strip()
            try:
                prazo_padrao = date.today().isoformat() if id_tarefa is None and not numero else None
                novo_prazo = ler_data(valor, prazo_padrao)
            except ValueError:
                self.avisar("Prazo inválido.", "Informe uma data no formato DD/MM/AAAA.", Gtk.MessageType.ERROR)
                entrada_prazo.grab_focus()
                continue
            try:
                sla = campos_sla.ler()
            except ValueError as erro:
                self.avisar("Dados do cliente ou SLA inválidos.", str(erro), Gtk.MessageType.ERROR, pai=dialogo)
                continue
            prioridade = escolha.get_active()
            status_redmine = ("", *STATUS_REDMINE)[status_card.get_active()]
            descricao = buffer.get_text(*buffer.get_bounds(), False).strip()
            if not titulo:
                continue
            responsavel = pessoa.get_text().strip() if status_redmine == AGUARDANDO else ""
            if id_tarefa is None:
                salvo = self.salvar(self.tarefas.criar, titulo, prioridade, descricao, criacao,
                                   novo_prazo, numero, link_salvo, status_redmine, responsavel, sla, pai=dialogo)
            else:
                salvo = self.salvar(self.tarefas.editar, id_tarefa, titulo, prioridade, descricao, criacao,
                                   novo_prazo, numero, link_salvo, status_redmine, responsavel, sla, pai=dialogo)
            if salvo:
                break
        dialogo.destroy()

        if resposta == Gtk.ResponseType.REJECT and id_tarefa is not None:
            confirmacao = Gtk.MessageDialog(
                transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.CANCEL, text="Excluir este card?"
            )
            confirmacao.format_secondary_text(tarefa.titulo)
            confirmacao.add_button("Excluir", Gtk.ResponseType.OK)
            confirmacao.set_default_response(Gtk.ResponseType.CANCEL)
            resposta = confirmacao.run()
            confirmacao.destroy()
            if resposta == Gtk.ResponseType.OK:
                self.salvar(self.tarefas.excluir, id_tarefa)
