from contextlib import closing, contextmanager
import sqlite3

from redmine import STATUS_REDMINE
from tempo import AGUARDANDO, JORNADA_PADRAO, Periodo, agora, jornada_do_texto, validar_intervalo


def criar_tabelas(conexao):
    conexao.execute("""
        CREATE TABLE historico (
            id INTEGER PRIMARY KEY,
            tarefa_id INTEGER NOT NULL REFERENCES tarefas(id) ON DELETE CASCADE,
            tipo TEXT NOT NULL CHECK (tipo IN ('trabalho', 'status')),
            status TEXT NOT NULL,
            pessoa TEXT NOT NULL,
            inicio TEXT NOT NULL,
            fim TEXT CHECK (fim IS NULL OR fim >= inicio)
        )
    """)
    conexao.execute("CREATE INDEX historico_card ON historico (tarefa_id, tipo, inicio)")
    conexao.execute("CREATE UNIQUE INDEX trabalho_ativo ON historico (tipo) WHERE tipo = 'trabalho' AND fim IS NULL")
    conexao.execute("CREATE UNIQUE INDEX status_ativo ON historico (tarefa_id) WHERE tipo = 'status' AND fim IS NULL")
    conexao.execute("CREATE TABLE jornada (id INTEGER PRIMARY KEY CHECK (id = 1), texto TEXT NOT NULL)")
    gravar_jornada(conexao, JORNADA_PADRAO)


def gravar_jornada(conexao, texto):
    jornada_do_texto(texto)
    conexao.execute("INSERT OR REPLACE INTO jornada (id, texto) VALUES (1, ?)", (texto,))


def inserir_periodo(conexao, tarefa, tipo, status, pessoa, inicio, fim):
    conexao.execute("""
        INSERT INTO historico (tarefa_id, tipo, status, pessoa, inicio, fim)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (tarefa, tipo, status, pessoa, inicio, fim))


def transicao_status(conexao, tarefa, status, pessoa, instante):
    encerrar(conexao, instante, "status", tarefa)
    if status:
        Historico.verificar_sobreposicao(conexao, tarefa, "status", instante, None)
        inserir_periodo(conexao, tarefa, "status", status, pessoa, instante, None)


def encerrar(conexao, instante, tipo, tarefa=None):
    filtro = " AND tarefa_id = ?" if tarefa is not None else ""
    parametros = (instante, tipo) if tarefa is None else (instante, tipo, tarefa)
    conexao.execute(
        "UPDATE historico SET fim = max(inicio, ?) WHERE tipo = ? AND fim IS NULL" + filtro, parametros
    )


def validar_periodo(tipo, status, pessoa, inicio, fim):
    if tipo not in ("trabalho", "status") or not isinstance(pessoa, str) or len(pessoa) > 180:
        raise ValueError("Registro de tempo inválido.")
    if tipo == "trabalho" and (status != "" or pessoa):
        raise ValueError("Uma sessão de trabalho contém campos inválidos.")
    if tipo == "status" and (status not in STATUS_REDMINE or (pessoa and status != AGUARDANDO)):
        raise ValueError("Status ou pessoa inválidos.")
    validar_intervalo(inicio, fim)


class Historico:
    def __init__(self, caminho):
        self.caminho = caminho

    @contextmanager
    def gravacao(self):
        with closing(sqlite3.connect(self.caminho)) as conexao, conexao:
            conexao.execute("PRAGMA foreign_keys = ON")
            conexao.execute("BEGIN IMMEDIATE")
            yield conexao

    @staticmethod
    def ler_periodos(conexao):
        linhas = conexao.execute("SELECT id, tarefa_id, tipo, status, pessoa, inicio, fim FROM historico ORDER BY inicio DESC, id DESC")
        return [Periodo(*linha) for linha in linhas]

    def listar(self):
        with closing(sqlite3.connect(self.caminho)) as conexao:
            return self.ler_periodos(conexao)

    @staticmethod
    def ler_jornada(conexao):
        return conexao.execute("SELECT texto FROM jornada WHERE id = 1").fetchone()[0]

    def jornada(self):
        with closing(sqlite3.connect(self.caminho)) as conexao:
            return self.ler_jornada(conexao)

    def salvar_jornada(self, texto):
        with self.gravacao() as conexao:
            gravar_jornada(conexao, texto)

    def alternar_trabalho(self, tarefa, instante=None):
        instante = instante or agora()
        with self.gravacao() as conexao:
            card = conexao.execute("SELECT concluida FROM tarefas WHERE id = ?", (tarefa,)).fetchone()
            if card is None or card[0]:
                raise ValueError("Selecione um card pendente para iniciar o cronômetro.")
            ativa = conexao.execute("SELECT tarefa_id FROM historico WHERE tipo = 'trabalho' AND fim IS NULL").fetchone()
            encerrar(conexao, instante, "trabalho")
            if ativa != (tarefa,):
                self.verificar_sobreposicao(conexao, tarefa, "trabalho", instante, None)
                inserir_periodo(conexao, tarefa, "trabalho", "", "", instante, None)

    @staticmethod
    def verificar_sobreposicao(conexao, tarefa, tipo, inicio, fim, registro=0):
        if fim == inicio:
            return
        sobrepoe = conexao.execute("""
            SELECT 1 FROM historico
            WHERE tarefa_id = ? AND tipo = ? AND id != ?
              AND (fim IS NULL OR (fim > inicio AND fim > ?))
              AND (? IS NULL OR inicio < ?)
            LIMIT 1
        """, (tarefa, tipo, registro, inicio, fim, fim)).fetchone()
        if sobrepoe:
            raise ValueError("Esse horário se sobrepõe a outro registro do mesmo card.")

    def salvar_periodo(self, tarefa, tipo, status, pessoa, inicio, fim, registro=None):
        validar_periodo(tipo, status, pessoa, inicio, fim)
        if (fim or inicio) > agora():
            raise ValueError("Informe horários que já ocorreram.")
        with self.gravacao() as conexao:
            card = conexao.execute(
                "SELECT concluida, status_redmine FROM tarefas WHERE id = ?", (tarefa,)
            ).fetchone()
            if not card:
                raise ValueError("O card não está mais disponível.")
            if fim is None and (card[0] or (tipo == "status" and status != card[1])):
                raise ValueError("Um registro em aberto precisa corresponder a um card pendente e ao seu status atual.")
            if tipo == "trabalho" and fim is None:
                outra = conexao.execute(
                    "SELECT 1 FROM historico WHERE tipo = 'trabalho' AND fim IS NULL AND id != ?",
                    (registro or 0,),
                ).fetchone()
                if outra:
                    raise ValueError("Já existe um cronômetro ativo. Pause-o antes de abrir outra sessão.")
            self.verificar_sobreposicao(conexao, tarefa, tipo, inicio, fim, registro or 0)
            if registro is None:
                inserir_periodo(conexao, tarefa, tipo, status, pessoa, inicio, fim)
            else:
                resultado = conexao.execute("""
                    UPDATE historico SET pessoa = ?, inicio = ?, fim = ?
                    WHERE id = ? AND tarefa_id = ? AND tipo = ? AND status = ?
                """, (pessoa, inicio, fim, registro, tarefa, tipo, status))
                if resultado.rowcount != 1:
                    raise ValueError("O registro de tempo não está mais disponível.")
