import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import backup
from historico import criar_tabelas
from repositorio import Tarefas
from config_local import carregar
from sla import DadosSLA, ordem_sla


class ClienteSLATest(unittest.TestCase):
    def test_cliente_digitado_reutiliza_nome_e_persiste_no_backup(self):
        with TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            repo = Tarefas(raiz / "origem.db")
            self.assertEqual(repo.listar_clientes(), [])
            for titulo, cliente in (("Um", "Cliente   Novo"), ("Dois", "cliente novo")):
                repo.criar(titulo, 0, "", None, None, "", "", "", sla=DadosSLA(cliente))
            self.assertEqual([card.cliente for card in repo.listar()], ["Cliente Novo", "Cliente Novo"])
            for card in repo.listar():
                repo.excluir(card.id)
            self.assertIn("Cliente Novo", repo.listar_clientes())
            arquivo = raiz / "backup.json"
            backup.exportar(repo, arquivo)
            destino = Tarefas(raiz / "destino.db")
            backup.restaurar(destino, arquivo)
            self.assertIn("Cliente Novo", destino.listar_clientes())

    def test_ordem_sla_prioriza_vencimento_e_desempata_por_criticidade(self):
        with TemporaryDirectory() as pasta:
            repo = Tarefas(Path(pasta) / "teste.db")
            entradas = (
                ("Pactuado", "NA", "2026-12-12T09:00"),
                ("Menos crítico", "2", "2026-12-12T08:00"),
                ("Mais crítico", "5", "2026-12-12T08:00"),
                ("Vence primeiro", "1", "2026-12-11T08:00"),
                ("Sem prazo", "5", None),
            )
            for titulo, criticidade, fim in entradas:
                repo.criar(titulo, 0, "", None, None, "", "", "", sla=DadosSLA("Cliente Exemplo", criticidade, None, fim))
            cards = repo.listar()
            self.assertTrue(all(card.cliente == "Cliente Exemplo" for card in cards))
            self.assertEqual([c.titulo for c in sorted(cards, key=lambda card: ordem_sla(card, ("5", "4", "3", "2", "1", "NA")))], [
                "Vence primeiro", "Mais crítico", "Menos crítico", "Pactuado", "Sem prazo",
            ])
            repo.editar(cards[0].id, "Editado", 0, "", None, None, "", "", "")
            self.assertEqual(repo.listar()[0].vencimento_sla, "2026-12-12T09:00")
            with self.assertRaises(ValueError):
                repo.criar("Inválido", 0, "", None, None, "", "", "", sla=DadosSLA("", "5"))

    def test_migracao_v5_e_backup_legado_preservam_historico(self):
        with TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            caminho = raiz / "v5.db"
            with sqlite3.connect(caminho) as conexao:
                conexao.execute("""
                    CREATE TABLE tarefas (
                        id INTEGER PRIMARY KEY, titulo TEXT NOT NULL, prioridade INTEGER NOT NULL,
                        concluida INTEGER NOT NULL DEFAULT 0, descricao TEXT NOT NULL DEFAULT '',
                        data_criacao TEXT, prazo TEXT, motivo_antecipacao TEXT,
                        numero_chamado TEXT NOT NULL DEFAULT '', link_chamado TEXT NOT NULL DEFAULT '',
                        status_redmine TEXT NOT NULL DEFAULT ''
                    )
                """)
                criar_tabelas(conexao)
                conexao.execute("INSERT INTO tarefas (titulo, prioridade, status_redmine) VALUES ('Legado', 0, 'Novo')")
                conexao.execute("""
                    INSERT INTO historico (tarefa_id, tipo, status, pessoa, inicio)
                    VALUES (1, 'status', 'Novo', '', '2026-12-11T08:00')
                """)
                conexao.execute("PRAGMA user_version = 5")
            repo = Tarefas(caminho)
            cards, historico, jornada, _ = repo.dados_backup()
            self.assertEqual((cards[0].titulo, cards[0].cliente), ("Legado", ""))
            self.assertEqual((historico[0].status, historico[0].inicio), ("Novo", "2026-12-11T08:00"))
            arquivo = raiz / "v5.json"
            arquivo.write_text(json.dumps({"formato": "todo-prioridades", "versao": 5,
                                           "tarefas": [card[:11] for card in cards],
                                           "historico": historico, "jornada": jornada}), encoding="utf-8")
            destino = Tarefas(raiz / "destino.db")
            backup.restaurar(destino, arquivo)
            self.assertEqual(destino.dados_backup(), repo.dados_backup())


    def test_perfil_local_opcional_e_ordenado(self):
        with TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "clientes.json"
            self.assertEqual(carregar(arquivo).clientes, ())
            arquivo.write_text(json.dumps({
                "clientes": ["Cliente Exemplo"],
                "sla": {"cliente": "Cliente Exemplo", "criticidades": {"U": "Urgente", "N": "Normal"}},
            }), encoding="utf-8")
            config = carregar(arquivo)
            self.assertTrue(config.tem_perfil_sla("cliente exemplo"))
            self.assertEqual(config.criticidades, (("U", "Urgente"), ("N", "Normal")))
            self.assertEqual(config.listar_clientes(["Cliente Novo"]), ("Cliente Novo", "Cliente Exemplo"))
