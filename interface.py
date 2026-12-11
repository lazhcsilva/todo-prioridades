from datetime import date
from pathlib import Path
import sqlite3

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

import backup
from redmine import STATUS_REDMINE, dados_do_chamado, link_do_chamado
from tarefas import PRIORIDADES, definir_prazo, situacao_prazo

FILTROS_PRAZO = ("Todos os prazos", "Vence hoje", "Atrasados")


class Janela(Gtk.ApplicationWindow):
    def __init__(self, aplicativo, tarefas):
        super().__init__(application=aplicativo, title="Tarefas por prioridade")
        self.tarefas = tarefas
        self.set_default_size(680, 460)

        cabecalho = Gtk.HeaderBar(title="Tarefas por prioridade", show_close_button=True)
        self.set_titlebar(cabecalho)
        adicionar = Gtk.Button(label="Novo card")
        adicionar.get_style_context().add_class("suggested-action")
        adicionar.connect("clicked", lambda _: self.editar())
        cabecalho.pack_end(adicionar)
        backup = Gtk.MenuButton(label="Backup")
        menu = Gtk.Menu()
        for rotulo, restaurar in (("Salvar backup…", False), ("Restaurar backup…", True)):
            item = Gtk.MenuItem(label=rotulo)
            item.connect("activate", self.gerenciar_backup, restaurar)
            menu.append(item)
        menu.show_all()
        backup.set_popup(menu)
        cabecalho.pack_start(backup)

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

        self.filtro_redmine = self.combo(("Todos os status do Redmine", "Sem status do Redmine", *STATUS_REDMINE))
        self.filtro_redmine.get_accessible().set_name("Filtrar por status do Redmine")
        self.filtro_redmine.connect("changed", self.atualizar)
        painel.pack_start(self.filtro_redmine, False, False, 0)

        rolagem = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        painel.pack_start(rolagem, True, True, 0)
        self.lista = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rolagem.add(self.lista)
        vazio = Gtk.Label(label="Nenhum card nesta visualização.", margin=24)
        self.lista.set_placeholder(vazio)
        self.contagem = Gtk.Label(xalign=0)
        painel.pack_end(self.contagem, False, False, 0)
        self.atualizar()

    @staticmethod
    def combo(opcoes, indice=0):
        combo = Gtk.ComboBoxText()
        for opcao in opcoes:
            combo.append_text(opcao)
        combo.set_active(indice)
        return combo

    def atualizar(self, *_):
        for linha in self.lista.get_children():
            self.lista.remove(linha)
        tarefas = self.tarefas.listar()
        status = self.status.get_active()
        filtro = self.prioridade.get_active()
        busca = self.busca.get_text().strip().casefold()
        busca_numero = busca.removeprefix("#")
        filtro_prazo = self.prazo.get_active()
        filtro_redmine = self.filtro_redmine.get_active()
        hoje = date.today().isoformat()
        for tarefa in tarefas:
            id_tarefa, titulo, prioridade, concluida, descricao, data_criacao, prazo, motivo, numero, link, status_redmine = tarefa
            if filtro_redmine and status_redmine != ("", *STATUS_REDMINE)[filtro_redmine - 1]:
                continue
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
            linha.pack_start(nome, True, True, 0)
            acoes = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
            linha.pack_end(acoes, False, False, 0)
            editar = self.botao_acao("document-edit-symbolic", "Editar")
            editar.connect("clicked", self.abrir_edicao, tarefa)
            acoes.pack_start(editar, False, False, 0)
            if numero and not link:
                link = link_do_chamado(numero)
            if link:
                abrir = self.botao_acao("external-link-symbolic", "Abrir no Redmine")
                abrir.connect("clicked", self.abrir_chamado, link)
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
            if descricao:
                texto = Gtk.Label(
                    label=descricao, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                    max_width_chars=60, selectable=True
                )
                conteudo.pack_start(texto, False, False, 0)
            criacao = date.fromisoformat(data_criacao).strftime("%d/%m/%Y") if data_criacao else "não registrada"
            dados = [f"Criação: {criacao}"]
            if prazo is not None:
                vencimento = date.fromisoformat(prazo).strftime("%d/%m/%Y")
                dados.append(f"Prazo: {vencimento}")
                if situacao:
                    dados.append("Vence hoje" if situacao == 1 else "Atrasado")
            if numero:
                dados.append(f"Chamado #{numero}")
            if status_redmine:
                dados.append(status_redmine)
            if not concluida and motivo is not None:
                dados.append(f"Passando na frente: {motivo}" if motivo else "Passando na frente")
            detalhes = Gtk.Label(label="  ·  ".join(dados), xalign=0, wrap=True,
                                 wrap_mode=Pango.WrapMode.WORD_CHAR)
            detalhes.get_style_context().add_class("dim-label")
            conteudo.pack_start(detalhes, False, False, 0)
            self.lista.add(card)
        pendentes = sum(not tarefa.concluida for tarefa in tarefas)
        self.contagem.set_text(f"Pendentes: {pendentes}  ·  Concluídas: {len(tarefas) - pendentes}")
        self.lista.show_all()

    def abrir_chamado(self, _botao, link):
        try:
            Gtk.show_uri_on_window(self, link, Gtk.get_current_event_time())
        except GLib.Error as erro:
            self.avisar("Falha ao abrir o chamado.", erro.message, Gtk.MessageType.ERROR)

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

    def avisar(self, mensagem, detalhes, tipo):
        aviso = Gtk.MessageDialog(
            transient_for=self, modal=True, message_type=tipo,
            buttons=Gtk.ButtonsType.CLOSE, text=mensagem
        )
        aviso.format_secondary_text(detalhes)
        aviso.run()
        aviso.destroy()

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

    def salvar(self, operacao, *argumentos):
        try:
            operacao(*argumentos)
        except sqlite3.Error as erro:
            self.avisar("Falha ao salvar a alteração.", str(erro), Gtk.MessageType.ERROR)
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
        if tarefa is None:
            id_tarefa, titulo, prioridade, descricao, prazo, numero, link, status_redmine = None, "", 1, "", None, "", "", ""
        else:
            id_tarefa, titulo, prioridade = tarefa.id, tarefa.titulo, tarefa.prioridade
            descricao, prazo = tarefa.descricao, tarefa.prazo
            numero, link, status_redmine = tarefa.numero_chamado, tarefa.link_chamado, tarefa.status_redmine
        dialogo = Gtk.Dialog(
            title="Editar card" if tarefa else "Novo card",
            transient_for=self, modal=True, default_width=390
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
        entrada_prazo = Gtk.Entry(placeholder_text="DD/MM/AAAA" if tarefa else "Hoje para afazeres sem chamado",
                                 activates_default=True)
        if prazo is not None:
            entrada_prazo.set_text(date.fromisoformat(prazo).strftime("%d/%m/%Y"))
        campos.pack_start(Gtk.Label(label="Prazo (opcional)", xalign=0, mnemonic_widget=entrada_prazo),
                          False, False, 0)
        campos.pack_start(entrada_prazo, False, False, 0)
        entrada_numero = Gtk.Entry(text=numero, activates_default=True, input_purpose=Gtk.InputPurpose.DIGITS)
        entrada_link = Gtk.Entry(text=link, placeholder_text="https://…/issues/123",
                                 activates_default=True, input_purpose=Gtk.InputPurpose.URL)
        for rotulo, campo in (("Número do chamado (opcional)", entrada_numero),
                              ("Link do Redmine (automático com número)", entrada_link)):
            campos.pack_start(Gtk.Label(label=rotulo, xalign=0, mnemonic_widget=campo), False, False, 0)
            campos.pack_start(campo, False, False, 0)
        status_card = self.combo(("Sem status do Redmine", *STATUS_REDMINE),
                                 ("", *STATUS_REDMINE).index(status_redmine))
        campos.pack_start(Gtk.Label(label="Status do Redmine", xalign=0, mnemonic_widget=status_card),
                          False, False, 0)
        campos.pack_start(status_card, False, False, 0)
        salvar.set_sensitive(bool(titulo.strip()))
        entrada.connect("changed", lambda campo: salvar.set_sensitive(bool(campo.get_text().strip())))
        dialogo.get_content_area().add(campos)
        campos.show_all()
        entrada.grab_focus()
        novo_prazo = None
        while True:
            resposta = dialogo.run()
            titulo = entrada.get_text().strip()
            if resposta != Gtk.ResponseType.OK:
                break
            try:
                numero, link = dados_do_chamado(titulo, entrada_numero.get_text(), entrada_link.get_text())
            except ValueError as erro:
                self.avisar("Dados do chamado inválidos.", str(erro), Gtk.MessageType.ERROR)
                continue
            valor = entrada_prazo.get_text().strip()
            try:
                prazo_padrao = date.today().isoformat() if id_tarefa is None and not (numero or link) else None
                novo_prazo = definir_prazo(valor, prazo_padrao)
            except ValueError:
                self.avisar("Prazo inválido.", "Informe uma data no formato DD/MM/AAAA.", Gtk.MessageType.ERROR)
                entrada_prazo.grab_focus()
            else:
                break
        prioridade = escolha.get_active()
        status_redmine = ("", *STATUS_REDMINE)[status_card.get_active()]
        descricao = buffer.get_text(*buffer.get_bounds(), False).strip()
        dialogo.destroy()

        if resposta == Gtk.ResponseType.OK and titulo:
            if id_tarefa is None:
                self.salvar(self.tarefas.criar, titulo, prioridade, descricao, date.today().isoformat(),
                            novo_prazo, numero, link, status_redmine)
            else:
                self.salvar(self.tarefas.editar, id_tarefa, titulo, prioridade, descricao,
                            novo_prazo, numero, link, status_redmine)
        elif resposta == Gtk.ResponseType.REJECT and id_tarefa is not None:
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
