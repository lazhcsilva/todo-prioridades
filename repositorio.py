from contextlib import closing
import sqlite3

from historico import Historico, criar_tabelas, encerrar, gravar_jornada, transicao_status, validar_periodo
from redmine import identidade_chamado
from sla import DadosSLA, normalizar_cliente, validar_sla
from tempo import agora
from tarefas import Card, PRIORIDADES, ordem_execucao, validar_tamanho_campos


class ChamadoDuplicado(ValueError):
    def __init__(self, numero):
        super().__init__(f"O chamado #{numero} já está cadastrado.")


def validar_chamados_unicos(tarefas):
    chamados = set()
    for card in tarefas:
        numero = identidade_chamado(card.titulo, card.numero_chamado, card.link_chamado)
        if not numero:
            continue
        if numero in chamados:
            raise ChamadoDuplicado(numero)
        chamados.add(numero)


def migrar_clientes(conexao):
    conexao.execute("CREATE TABLE clientes (chave TEXT PRIMARY KEY, nome TEXT NOT NULL)")
    conexao.execute("ALTER TABLE tarefas ADD COLUMN cliente TEXT NOT NULL DEFAULT ''")
    conexao.execute("ALTER TABLE tarefas ADD COLUMN criticidade_sla TEXT NOT NULL DEFAULT ''")
    conexao.execute("ALTER TABLE tarefas ADD COLUMN inicio_sla TEXT")
    conexao.execute("ALTER TABLE tarefas ADD COLUMN vencimento_sla TEXT")
    conexao.execute("PRAGMA user_version = 7")


def registrar_cliente(conexao, cliente):
    if not cliente:
        return ""
    chave = cliente.casefold()
    conexao.execute("INSERT OR IGNORE INTO clientes (chave, nome) VALUES (?, ?)", (chave, cliente))
    return conexao.execute("SELECT nome FROM clientes WHERE chave = ?", (chave,)).fetchone()[0]


class Tarefas:
    def __init__(self, caminho):
        self.caminho = caminho
        self.historico = Historico(caminho)
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("BEGIN IMMEDIATE")
            versao = conexao.execute("PRAGMA user_version").fetchone()[0]
            if versao >= 7:
                return
            if versao == 6:
                colunas = [linha[1] for linha in conexao.execute("PRAGMA table_info(tarefas)")]
                # Na versão 6, o campo de criticidade precedia o início do SLA.
                anterior = colunas[colunas.index("inicio_sla") - 1]
                if anterior != "criticidade_sla":
                    identificador = '"' + anterior.replace('"', '""') + '"'
                    conexao.execute(f"ALTER TABLE tarefas RENAME COLUMN {identificador} TO criticidade_sla")
                conexao.execute("PRAGMA user_version = 7")
                return
            if versao >= 4:
                if versao == 4:
                    criar_tabelas(conexao)
                migrar_clientes(conexao)
                return
            if versao:
                if versao == 1:
                    conexao.execute("ALTER TABLE tarefas ADD COLUMN motivo_antecipacao TEXT")
                if versao < 3:
                    conexao.execute("ALTER TABLE tarefas ADD COLUMN numero_chamado TEXT NOT NULL DEFAULT ''")
                    conexao.execute("ALTER TABLE tarefas ADD COLUMN link_chamado TEXT NOT NULL DEFAULT ''")
                conexao.execute("ALTER TABLE tarefas ADD COLUMN status_redmine TEXT NOT NULL DEFAULT ''")
                criar_tabelas(conexao)
                migrar_clientes(conexao)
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
                    prazo TEXT,
                    motivo_antecipacao TEXT,
                    numero_chamado TEXT NOT NULL DEFAULT '',
                    link_chamado TEXT NOT NULL DEFAULT '',
                    status_redmine TEXT NOT NULL DEFAULT ''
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
            criar_tabelas(conexao)
            migrar_clientes(conexao)

    def _executar(self, sql, parametros=()):
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("PRAGMA foreign_keys = ON")
            cursor = conexao.execute(sql, parametros)
            return cursor.fetchall() if cursor.description else None

    def listar(self):
        with closing(sqlite3.connect(self.caminho)) as conexao:
            return self.ler_cards(conexao)

    @staticmethod
    def ler_cards(conexao):
        linhas = conexao.execute("""
            SELECT id, titulo, prioridade, concluida, descricao, data_criacao, prazo,
                   motivo_antecipacao, numero_chamado, link_chamado, status_redmine,
                   cliente, criticidade_sla, inicio_sla, vencimento_sla
            FROM tarefas
        """)
        return sorted((Card(*linha) for linha in linhas), key=ordem_execucao)

    @staticmethod
    def ler_clientes(conexao):
        return [nome for nome, in conexao.execute("SELECT nome FROM clientes ORDER BY chave")]

    def listar_clientes(self):
        with closing(sqlite3.connect(self.caminho)) as conexao:
            return self.ler_clientes(conexao)

    def dados_backup(self):
        with closing(sqlite3.connect(self.caminho)) as conexao:
            conexao.execute("BEGIN")
            return (self.ler_cards(conexao), self.historico.ler_periodos(conexao),
                    self.historico.ler_jornada(conexao), self.ler_clientes(conexao))

    @staticmethod
    def verificar_chamado(conexao, titulo, numero, link, id_tarefa=None):
        identidade = identidade_chamado(titulo, numero, link)
        if not identidade:
            return
        linhas = conexao.execute("SELECT id, titulo, numero_chamado, link_chamado FROM tarefas")
        for id_existente, titulo_existente, numero_existente, link_existente in linhas:
            if id_existente != id_tarefa and identidade == identidade_chamado(
                titulo_existente, numero_existente, link_existente
            ):
                raise ChamadoDuplicado(identidade)

    def criar(self, titulo, prioridade, descricao, data_criacao, prazo, numero, link, status, pessoa="", sla=DadosSLA()):
        validar_tamanho_campos(titulo=titulo, descricao=descricao, numero_chamado=numero, link_chamado=link)
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("BEGIN IMMEDIATE")
            self.verificar_chamado(conexao, titulo, numero, link)
            sla = validar_sla(sla)
            cliente = registrar_cliente(conexao, sla.cliente)
            cursor = conexao.execute("""
                INSERT INTO tarefas (
                    titulo, prioridade, descricao, data_criacao, prazo,
                    numero_chamado, link_chamado, status_redmine,
                    cliente, criticidade_sla, inicio_sla, vencimento_sla
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (titulo, prioridade, descricao, data_criacao, prazo, numero, link, status,
                  cliente, sla.criticidade, sla.inicio, sla.vencimento))
            if status:
                instante = agora()
                validar_periodo("status", status, pessoa, instante, None)
                transicao_status(conexao, cursor.lastrowid, status, pessoa, instante)

    def editar(self, id_tarefa, titulo, prioridade, descricao, data_criacao, prazo, numero, link, status, pessoa="", sla=None):
        validar_tamanho_campos(titulo=titulo, descricao=descricao, numero_chamado=numero, link_chamado=link)
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("BEGIN IMMEDIATE")
            self.verificar_chamado(conexao, titulo, numero, link, id_tarefa)
            anterior = conexao.execute(
                """SELECT status_redmine, concluida, cliente, criticidade_sla, inicio_sla, vencimento_sla
                   FROM tarefas WHERE id = ?""", (id_tarefa,)
            ).fetchone()
            if anterior is None:
                raise ValueError("O card não está mais disponível.")
            sla = validar_sla(sla if sla is not None else DadosSLA(*anterior[2:]))
            cliente = registrar_cliente(conexao, sla.cliente)
            conexao.execute("""
                UPDATE tarefas SET titulo = ?, prioridade = ?, descricao = ?, data_criacao = ?, prazo = ?,
                    numero_chamado = ?, link_chamado = ?, status_redmine = ?,
                    cliente = ?, criticidade_sla = ?, inicio_sla = ?, vencimento_sla = ? WHERE id = ?
            """, (titulo, prioridade, descricao, data_criacao, prazo, numero, link, status,
                  cliente, sla.criticidade, sla.inicio, sla.vencimento, id_tarefa))
            if not anterior[1] and anterior[0] != status:
                instante = agora()
                if status:
                    validar_periodo("status", status, pessoa, instante, None)
                transicao_status(conexao, id_tarefa, status, pessoa, instante)

    def excluir(self, id_tarefa):
        self._executar("DELETE FROM tarefas WHERE id = ?", (id_tarefa,))

    def alterar_prioridade(self, id_tarefa, prioridade):
        self._executar("UPDATE tarefas SET prioridade = ? WHERE id = ?", (prioridade, id_tarefa))

    def alterar_conclusao(self, id_tarefa, concluida):
        with self.historico.gravacao() as conexao:
            anterior = conexao.execute(
                "SELECT concluida, status_redmine FROM tarefas WHERE id = ?", (id_tarefa,)
            ).fetchone()
            conexao.execute("UPDATE tarefas SET concluida = ?, motivo_antecipacao = NULL WHERE id = ?",
                            (int(concluida), id_tarefa))
            if anterior and anterior[0] != concluida:
                instante = agora()
                if concluida:
                    encerrar(conexao, instante, "trabalho", id_tarefa)
                transicao_status(conexao, id_tarefa, "" if concluida else anterior[1], "", instante)

    def antecipar(self, id_tarefa, motivo):
        validar_tamanho_campos(motivo_antecipacao=motivo)
        self._executar("UPDATE tarefas SET motivo_antecipacao = ? WHERE id = ? AND concluida = 0",
                       (motivo, id_tarefa))

    def desfazer_antecipacao(self, id_tarefa):
        self._executar("UPDATE tarefas SET motivo_antecipacao = NULL WHERE id = ?", (id_tarefa,))

    def substituir_todas(self, tarefas, periodos=(), jornada=None, clientes=None):
        validar_chamados_unicos(tarefas)
        with self.historico.gravacao() as conexao:
            conexao.execute("DELETE FROM tarefas")
            if clientes is not None:
                conexao.execute("DELETE FROM clientes")
                for cliente in clientes:
                    registrar_cliente(conexao, normalizar_cliente(cliente))
                for card in tarefas:
                    registrar_cliente(conexao, normalizar_cliente(card.cliente))
            conexao.executemany("""
                INSERT INTO tarefas (
                    id, titulo, prioridade, concluida, descricao, data_criacao, prazo,
                    motivo_antecipacao, numero_chamado, link_chamado, status_redmine,
                    cliente, criticidade_sla, inicio_sla, vencimento_sla
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, tarefas)
            conexao.executemany("""
                INSERT INTO historico (id, tarefa_id, tipo, status, pessoa, inicio, fim)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, periodos)
            if jornada is not None:
                gravar_jornada(conexao, jornada)
