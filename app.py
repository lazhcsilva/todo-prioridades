#!/usr/bin/python3
from contextlib import closing
from datetime import date
from pathlib import Path

import sqlite3

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk, Pango

PRIORIDADES = ("1", "2", "3")


class Tarefas:
    def __init__(self, caminho):
        self.caminho = caminho
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("BEGIN IMMEDIATE")
            conexao.execute("""
                CREATE TABLE IF NOT EXISTS tarefas (
                    id INTEGER PRIMARY KEY,
                    titulo TEXT NOT NULL,
                    prioridade INTEGER NOT NULL CHECK (prioridade BETWEEN 0 AND 2),
                    concluida INTEGER NOT NULL DEFAULT 0 CHECK (concluida IN (0, 1)),
                    descricao TEXT NOT NULL DEFAULT '',
                    data_criacao TEXT
                )
            """)
            colunas = {coluna[1] for coluna in conexao.execute("PRAGMA table_info(tarefas)")}
            if "descricao" not in colunas:
                conexao.execute("ALTER TABLE tarefas ADD COLUMN descricao TEXT NOT NULL DEFAULT ''")
            if "data_criacao" not in colunas:
                conexao.execute("ALTER TABLE tarefas ADD COLUMN data_criacao TEXT")

    def executar(self, sql, parametros=()):
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            cursor = conexao.execute(sql, parametros)
            return cursor.fetchall() if cursor.description else None

    def listar(self):
        return self.executar("""
            SELECT id, titulo, prioridade, concluida, descricao, data_criacao
            FROM tarefas
            ORDER BY concluida, prioridade, id
        """)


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

        painel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=16)
        self.add(painel)
        filtros = Gtk.Box(spacing=8)
        painel.pack_start(filtros, False, False, 0)
        self.status = self.combo(("Todas", "Pendentes", "Concluídas"))
        self.prioridade = self.combo(("Todas as prioridades", *PRIORIDADES))
        for filtro in (self.status, self.prioridade):
            filtros.pack_start(filtro, False, False, 0)
            filtro.connect("changed", self.atualizar)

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
        for id_tarefa, titulo, prioridade, concluida, descricao, data_criacao in tarefas:
            if status and concluida != status - 1:
                continue
            if filtro and prioridade != filtro - 1:
                continue
            card = Gtk.Frame(margin_bottom=10)
            conteudo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
            card.add(conteudo)
            linha = Gtk.Box(spacing=12)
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
            editar = Gtk.Button(label="Editar")
            editar.connect("clicked", self.abrir_edicao, (id_tarefa, titulo, prioridade, descricao))
            linha.pack_end(editar, False, False, 0)
            if descricao:
                texto = Gtk.Label(
                    label=descricao, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                    max_width_chars=60, selectable=True
                )
                conteudo.pack_start(texto, False, False, 0)
            criacao = date.fromisoformat(data_criacao).strftime("%d/%m/%Y") if data_criacao else "não registrada"
            detalhes = Gtk.Label(label=f"Prioridade {PRIORIDADES[prioridade]}  ·  Criação: {criacao}", xalign=0)
            detalhes.get_style_context().add_class("dim-label")
            conteudo.pack_start(detalhes, False, False, 0)
            self.lista.add(card)
        pendentes = sum(not tarefa[3] for tarefa in tarefas)
        self.contagem.set_text(f"Pendentes: {pendentes}  ·  Concluídas: {len(tarefas) - pendentes}")
        self.lista.show_all()

    def salvar(self, sql, parametros):
        try:
            self.tarefas.executar(sql, parametros)
        except sqlite3.Error as erro:
            aviso = Gtk.MessageDialog(
                transient_for=self, modal=True, message_type=Gtk.MessageType.ERROR,
                buttons=Gtk.ButtonsType.CLOSE, text="Falha ao salvar a alteração."
            )
            aviso.format_secondary_text(str(erro))
            aviso.run()
            aviso.destroy()
            self.atualizar()
            return False
        self.atualizar()
        return True

    def alternar(self, botao, id_tarefa):
        self.salvar("UPDATE tarefas SET concluida = ? WHERE id = ?",
                    (int(botao.get_active()), id_tarefa))

    def abrir_edicao(self, _botao, tarefa):
        self.editar(tarefa)

    def editar(self, tarefa=None):
        id_tarefa, titulo, prioridade, descricao = tarefa or (None, "", 1, "")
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
        entrada.connect("changed", lambda campo: salvar.set_sensitive(bool(campo.get_text().strip())))
        salvar.set_sensitive(bool(titulo.strip()))
        dialogo.get_content_area().add(campos)
        campos.show_all()
        entrada.grab_focus()
        resposta = dialogo.run()
        titulo = entrada.get_text().strip()
        prioridade = escolha.get_active()
        descricao = buffer.get_text(*buffer.get_bounds(), False).strip()
        dialogo.destroy()

        if resposta == Gtk.ResponseType.OK and titulo:
            if id_tarefa is None:
                self.salvar(
                    "INSERT INTO tarefas (titulo, prioridade, descricao, data_criacao) VALUES (?, ?, ?, ?)",
                    (titulo, prioridade, descricao, date.today().isoformat())
                )
            else:
                self.salvar("UPDATE tarefas SET titulo = ?, prioridade = ?, descricao = ? WHERE id = ?",
                            (titulo, prioridade, descricao, id_tarefa))
        elif resposta == Gtk.ResponseType.REJECT and id_tarefa is not None:
            confirmacao = Gtk.MessageDialog(
                transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.CANCEL, text="Excluir este card?"
            )
            confirmacao.format_secondary_text(tarefa[1])
            confirmacao.add_button("Excluir", Gtk.ResponseType.OK)
            confirmacao.set_default_response(Gtk.ResponseType.CANCEL)
            resposta = confirmacao.run()
            confirmacao.destroy()
            if resposta == Gtk.ResponseType.OK:
                self.salvar("DELETE FROM tarefas WHERE id = ?", (id_tarefa,))


def ativar(aplicativo):
    janela = aplicativo.get_active_window()
    if janela is None:
        pasta = Path(GLib.get_user_data_dir()) / "todo-prioridades"
        pasta.mkdir(parents=True, exist_ok=True)
        janela = Janela(aplicativo, Tarefas(pasta / "tarefas.sqlite3"))
        janela.show_all()
    janela.present()


if __name__ == "__main__":
    aplicativo = Gtk.Application(
        application_id="io.github.TodoPrioridades",
        flags=Gio.ApplicationFlags.FLAGS_NONE
    )
    aplicativo.connect("activate", ativar)
    raise SystemExit(aplicativo.run())
