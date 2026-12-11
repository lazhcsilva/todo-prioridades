from contextlib import closing
import sqlite3

from redmine import identidade_chamado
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


class Tarefas:
    def __init__(self, caminho):
        self.caminho = caminho
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("BEGIN IMMEDIATE")
            versao = conexao.execute("PRAGMA user_version").fetchone()[0]
            if versao >= 4:
                return
            if versao:
                if versao == 1:
                    conexao.execute("ALTER TABLE tarefas ADD COLUMN motivo_antecipacao TEXT")
                if versao < 3:
                    conexao.execute("ALTER TABLE tarefas ADD COLUMN numero_chamado TEXT NOT NULL DEFAULT ''")
                    conexao.execute("ALTER TABLE tarefas ADD COLUMN link_chamado TEXT NOT NULL DEFAULT ''")
                conexao.execute("ALTER TABLE tarefas ADD COLUMN status_redmine TEXT NOT NULL DEFAULT ''")
                conexao.execute("PRAGMA user_version = 4")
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
            conexao.execute("PRAGMA user_version = 4")

    def _executar(self, sql, parametros=()):
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            cursor = conexao.execute(sql, parametros)
            return cursor.fetchall() if cursor.description else None

    def listar(self):
        linhas = self._executar("""
            SELECT id, titulo, prioridade, concluida, descricao, data_criacao, prazo,
                   motivo_antecipacao, numero_chamado, link_chamado, status_redmine
            FROM tarefas
        """)
        return sorted((Card(*linha) for linha in linhas), key=ordem_execucao)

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

    def criar(self, titulo, prioridade, descricao, data_criacao, prazo, numero, link, status):
        validar_tamanho_campos(titulo=titulo, descricao=descricao, numero_chamado=numero, link_chamado=link)
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("BEGIN IMMEDIATE")
            self.verificar_chamado(conexao, titulo, numero, link)
            conexao.execute("""
                INSERT INTO tarefas (
                    titulo, prioridade, descricao, data_criacao, prazo,
                    numero_chamado, link_chamado, status_redmine
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (titulo, prioridade, descricao, data_criacao, prazo, numero, link, status))

    def editar(self, id_tarefa, titulo, prioridade, descricao, data_criacao, prazo, numero, link, status):
        validar_tamanho_campos(titulo=titulo, descricao=descricao, numero_chamado=numero, link_chamado=link)
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("BEGIN IMMEDIATE")
            self.verificar_chamado(conexao, titulo, numero, link, id_tarefa)
            conexao.execute("""
                UPDATE tarefas SET titulo = ?, prioridade = ?, descricao = ?, data_criacao = ?, prazo = ?,
                    numero_chamado = ?, link_chamado = ?, status_redmine = ? WHERE id = ?
            """, (titulo, prioridade, descricao, data_criacao, prazo, numero, link, status, id_tarefa))

    def excluir(self, id_tarefa):
        self._executar("DELETE FROM tarefas WHERE id = ?", (id_tarefa,))

    def alterar_prioridade(self, id_tarefa, prioridade):
        self._executar("UPDATE tarefas SET prioridade = ? WHERE id = ?", (prioridade, id_tarefa))

    def alterar_conclusao(self, id_tarefa, concluida):
        self._executar("UPDATE tarefas SET concluida = ?, motivo_antecipacao = NULL WHERE id = ?",
                       (int(concluida), id_tarefa))

    def antecipar(self, id_tarefa, motivo):
        validar_tamanho_campos(motivo_antecipacao=motivo)
        self._executar("UPDATE tarefas SET motivo_antecipacao = ? WHERE id = ? AND concluida = 0",
                       (motivo, id_tarefa))

    def desfazer_antecipacao(self, id_tarefa):
        self._executar("UPDATE tarefas SET motivo_antecipacao = NULL WHERE id = ?", (id_tarefa,))

    def substituir_todas(self, tarefas):
        validar_chamados_unicos(tarefas)
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("DELETE FROM tarefas")
            conexao.executemany("""
                INSERT INTO tarefas (
                    id, titulo, prioridade, concluida, descricao, data_criacao, prazo,
                    motivo_antecipacao, numero_chamado, link_chamado, status_redmine
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, tarefas)
