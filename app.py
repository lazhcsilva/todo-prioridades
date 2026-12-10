#!/usr/bin/python3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import json
import sqlite3
from tempfile import NamedTemporaryFile

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk, Pango

PRIORIDADES = tuple(str(numero) for numero in range(1, 11))
FILTROS_PRAZO = ("Todos os prazos", "Vence hoje", "Atrasados")


def situacao_prazo(prazo, concluida, hoje):
    if prazo is None or concluida:
        return 0
    if prazo == hoje:
        return 1
    return 2 if prazo < hoje else 0


class Tarefas:
    def __init__(self, caminho):
        self.caminho = caminho
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("BEGIN IMMEDIATE")
            versao = conexao.execute("PRAGMA user_version").fetchone()[0]
            if versao >= 1:
                return

            colunas = {coluna[1] for coluna in conexao.execute("PRAGMA table_info(tarefas)")}
            if colunas:
                conexao.execute("ALTER TABLE tarefas RENAME TO tarefas_anteriores")

            conexao.execute(f"""
                CREATE TABLE tarefas (
                    id INTEGER PRIMARY KEY,
                    titulo TEXT NOT NULL,
                    prioridade INTEGER NOT NULL CHECK (prioridade BETWEEN 0 AND {len(PRIORIDADES) - 1}),
                    concluida INTEGER NOT NULL DEFAULT 0 CHECK (concluida IN (0, 1)),
                    descricao TEXT NOT NULL DEFAULT '',
                    data_criacao TEXT,
                    prazo TEXT
                )
            """)
            if colunas:
                descricao = "descricao" if "descricao" in colunas else "''"
                criacao = "data_criacao" if "data_criacao" in colunas else "NULL"
                prazo = "prazo" if "prazo" in colunas else "NULL"
                conexao.execute(f"""
                    INSERT INTO tarefas (id, titulo, prioridade, concluida, descricao, data_criacao, prazo)
                    SELECT id, titulo, prioridade, concluida, {descricao}, {criacao}, {prazo}
                    FROM tarefas_anteriores
                """)
                conexao.execute("DROP TABLE tarefas_anteriores")
            conexao.execute("PRAGMA user_version = 1")

    def executar(self, sql, parametros=()):
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            cursor = conexao.execute(sql, parametros)
            return cursor.fetchall() if cursor.description else None

    def listar(self):
        return self.executar("""
            SELECT id, titulo, prioridade, concluida, descricao, data_criacao, prazo
            FROM tarefas
            ORDER BY concluida, prioridade, id
        """)

    def exportar(self, destino):
        if destino.exists() and destino.samefile(self.caminho):
            raise ValueError("Escolha um arquivo diferente do banco de tarefas.")
        dados = {"formato": "todo-prioridades", "versao": 1, "tarefas": self.listar()}
        temporario = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=destino.parent, delete=False
            ) as arquivo:
                temporario = Path(arquivo.name)
                json.dump(dados, arquivo, ensure_ascii=False, indent=2)
            temporario.replace(destino)
        finally:
            if temporario is not None:
                temporario.unlink(missing_ok=True)

    def restaurar(self, origem):
        dados = json.loads(origem.read_text(encoding="utf-8"))
        if (not isinstance(dados, dict) or dados.get("formato") != "todo-prioridades"
                or type(dados.get("versao")) is not int or dados["versao"] != 1
                or not isinstance(dados.get("tarefas"), list)):
            raise ValueError("O arquivo não é um backup compatível do aplicativo.")

        tarefas = dados["tarefas"]
        ids = set()
        for tarefa in tarefas:
            if not isinstance(tarefa, list) or len(tarefa) != 7:
                raise ValueError("O backup contém um card com formato inválido.")
            id_tarefa, titulo, prioridade, concluida, descricao, criacao, prazo = tarefa
            if (type(id_tarefa) is not int or not 0 < id_tarefa < 2**63 or id_tarefa in ids
                    or not isinstance(titulo, str) or not titulo.strip()
                    or type(prioridade) is not int or not 0 <= prioridade < len(PRIORIDADES)
                    or type(concluida) is not int or concluida not in (0, 1)
                    or not isinstance(descricao, str)):
                raise ValueError("O backup contém dados de card inválidos.")
            for valor in (criacao, prazo):
                if valor is not None and (
                    not isinstance(valor, str) or date.fromisoformat(valor).isoformat() != valor
                ):
                    raise ValueError("O backup contém uma data inválida.")
            ids.add(id_tarefa)

        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("DELETE FROM tarefas")
            conexao.executemany("""
                INSERT INTO tarefas (id, titulo, prioridade, concluida, descricao, data_criacao, prazo)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, tarefas)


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
        self.busca = Gtk.SearchEntry(placeholder_text="Buscar por título ou descrição")
        self.busca.get_accessible().set_name("Buscar por título ou descrição")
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
        filtro_prazo = self.prazo.get_active()
        hoje = date.today().isoformat()
        for id_tarefa, titulo, prioridade, concluida, descricao, data_criacao, prazo in tarefas:
            if status and concluida != status - 1:
                continue
            if filtro and prioridade != filtro - 1:
                continue
            situacao = situacao_prazo(prazo, concluida, hoje)
            if filtro_prazo and filtro_prazo != situacao:
                continue
            if busca and busca not in titulo.casefold() and busca not in descricao.casefold():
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
            editar.connect("clicked", self.abrir_edicao, (id_tarefa, titulo, prioridade, descricao, prazo))
            linha.pack_end(editar, False, False, 0)
            prioridade_card = self.combo(PRIORIDADES, prioridade)
            prioridade_card.set_tooltip_text("Alterar prioridade")
            prioridade_card.get_accessible().set_name(f"Prioridade de {titulo}")
            prioridade_card.connect("changed", self.alterar_prioridade, id_tarefa)
            linha.pack_end(prioridade_card, False, False, 0)
            linha.pack_end(Gtk.Label(label="Prioridade"), False, False, 0)
            if descricao:
                texto = Gtk.Label(
                    label=descricao, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                    max_width_chars=60, selectable=True
                )
                conteudo.pack_start(texto, False, False, 0)
            criacao = date.fromisoformat(data_criacao).strftime("%d/%m/%Y") if data_criacao else "não registrada"
            detalhes = Gtk.Label(label=f"Criação: {criacao}", xalign=0)
            detalhes.get_style_context().add_class("dim-label")
            conteudo.pack_start(detalhes, False, False, 0)
            if prazo is not None:
                vencimento = date.fromisoformat(prazo).strftime("%d/%m/%Y")
                texto_prazo = f"Prazo: {vencimento}"
                if situacao:
                    texto_prazo += f" · {'Vence hoje' if situacao == 1 else 'Atrasado'}"
                conteudo.pack_start(Gtk.Label(label=texto_prazo, xalign=0), False, False, 0)
            self.lista.add(card)
        pendentes = sum(not tarefa[3] for tarefa in tarefas)
        self.contagem.set_text(f"Pendentes: {pendentes}  ·  Concluídas: {len(tarefas) - pendentes}")
        self.lista.show_all()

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
                self.tarefas.restaurar(Path(caminho))
                self.atualizar()
            else:
                self.tarefas.exportar(Path(caminho))
        except (OSError, ValueError, sqlite3.Error) as erro:
            self.avisar(f"Falha ao {titulo.lower()}.", str(erro), Gtk.MessageType.ERROR)
        else:
            mensagem = "Backup restaurado." if restaurar else "Backup salvo."
            self.avisar(mensagem, caminho, Gtk.MessageType.INFO)

    def salvar(self, sql, parametros):
        try:
            self.tarefas.executar(sql, parametros)
        except sqlite3.Error as erro:
            self.avisar("Falha ao salvar a alteração.", str(erro), Gtk.MessageType.ERROR)
            self.atualizar()
            return False
        self.atualizar()
        return True

    def alterar_prioridade(self, combo, id_tarefa):
        self.salvar("UPDATE tarefas SET prioridade = ? WHERE id = ?",
                    (combo.get_active(), id_tarefa))

    def alternar(self, botao, id_tarefa):
        self.salvar("UPDATE tarefas SET concluida = ? WHERE id = ?",
                    (int(botao.get_active()), id_tarefa))

    def abrir_edicao(self, _botao, tarefa):
        self.editar(tarefa)

    def editar(self, tarefa=None):
        id_tarefa, titulo, prioridade, descricao, prazo = tarefa or (None, "", 1, "", None)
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
        entrada_prazo = Gtk.Entry(placeholder_text="DD/MM/AAAA", activates_default=True)
        if prazo is not None:
            entrada_prazo.set_text(date.fromisoformat(prazo).strftime("%d/%m/%Y"))
        campos.pack_start(Gtk.Label(label="Prazo (opcional)", xalign=0, mnemonic_widget=entrada_prazo),
                          False, False, 0)
        campos.pack_start(entrada_prazo, False, False, 0)
        salvar.set_sensitive(bool(titulo.strip()))
        entrada.connect("changed", lambda campo: salvar.set_sensitive(bool(campo.get_text().strip())))
        dialogo.get_content_area().add(campos)
        campos.show_all()
        entrada.grab_focus()
        novo_prazo = None
        while True:
            resposta = dialogo.run()
            titulo = entrada.get_text().strip()
            valor = entrada_prazo.get_text().strip()
            if resposta != Gtk.ResponseType.OK or not valor:
                break
            try:
                novo_prazo = datetime.strptime(valor, "%d/%m/%Y").date().isoformat()
            except ValueError:
                self.avisar("Prazo inválido.", "Informe uma data no formato DD/MM/AAAA.", Gtk.MessageType.ERROR)
                entrada_prazo.grab_focus()
            else:
                break
        prioridade = escolha.get_active()
        descricao = buffer.get_text(*buffer.get_bounds(), False).strip()
        dialogo.destroy()

        if resposta == Gtk.ResponseType.OK and titulo:
            if id_tarefa is None:
                self.salvar(
                    "INSERT INTO tarefas (titulo, prioridade, descricao, data_criacao, prazo) VALUES (?, ?, ?, ?, ?)",
                    (titulo, prioridade, descricao, date.today().isoformat(), novo_prazo)
                )
            else:
                self.salvar("UPDATE tarefas SET titulo = ?, prioridade = ?, descricao = ?, prazo = ? WHERE id = ?",
                            (titulo, prioridade, descricao, novo_prazo, id_tarefa))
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
