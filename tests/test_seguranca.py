import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import backup
from redmine import URL_CHAMADO_REDMINE, link_do_chamado, numero_do_card
from repositorio import ChamadoDuplicado, Tarefas
from tarefas import LIMITES_TEXTO


class RedmineTest(unittest.TestCase):
    def test_link_salvo_nao_define_destino_do_chamado(self):
        numero = numero_do_card("Chamado", "123", "https://site.example/issues/123")
        self.assertEqual(link_do_chamado(numero), URL_CHAMADO_REDMINE + "123")

    def test_reconhece_link_oficial_antigo(self):
        self.assertEqual(numero_do_card("Chamado", "", URL_CHAMADO_REDMINE + "123"), "123")

    def test_ignora_links_fora_do_padrao(self):
        for link in (
            "https://site.example/issues/123",
            "https://redmine.gruporas.com.br.example/issues/123",
            "http://redmine.gruporas.com.br/issues/123",
            URL_CHAMADO_REDMINE + "123?redirect=outro",
        ):
            with self.subTest(link=link):
                self.assertEqual(numero_do_card("Chamado", "", link), "")

    def test_nao_aceita_endereco_como_numero(self):
        with self.assertRaises(ValueError):
            link_do_chamado("https://site.example/issues/123")


class BackupTest(unittest.TestCase):
    def test_limite_do_arquivo(self):
        with TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "backup.json"
            arquivo.write_bytes(b"x" * 33)
            with patch.object(backup, "LIMITE_BACKUP_BYTES", 32):
                with self.assertRaisesRegex(ValueError, "limite"):
                    backup.ler_backup(arquivo)

    def test_campos_e_quantidade_invalidados_antes_da_restauracao(self):
        with TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            repo = Tarefas(raiz / "tarefas.db")
            repo.criar("Existente", 0, "", None, None, "", "", "")
            antes = repo.listar()
            arquivo = raiz / "backup.json"
            card = [2, "Título", 0, 0, "", None, None, None, "", "", ""]
            dados = {"formato": "todo-prioridades", "versao": 4, "tarefas": [card]}
            arquivo.write_text(json.dumps(dados), encoding="utf-8")
            with patch.object(backup, "LIMITE_CARDS", 0):
                with self.assertRaisesRegex(ValueError, "limite"):
                    backup.restaurar(repo, arquivo)
            self.assertEqual(repo.listar(), antes)

            card[1] = "x" * 181
            arquivo.write_text(json.dumps(dados), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "titulo"):
                backup.restaurar(repo, arquivo)
            self.assertEqual(repo.listar(), antes)


    def test_limite_de_descricao_e_aplicado_ao_salvar(self):
        with TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            repo = Tarefas(raiz / "tarefas.db")
            descricao = "x" * LIMITES_TEXTO["descricao"]
            with self.assertRaisesRegex(ValueError, "descricao"):
                repo.criar("Novo", 0, descricao + "x", None, None, "", "", "")
            self.assertEqual(repo.listar(), [])

            repo.criar("No limite", 0, descricao, None, None, "", "", "")
            antes = repo.listar()
            with self.assertRaisesRegex(ValueError, "descricao"):
                repo.editar(antes[0].id, "Editado", 0, descricao + "x", None, None, "", "", "")
            self.assertEqual(repo.listar(), antes)
            arquivo = raiz / "backup.json"
            backup.exportar(repo, arquivo)
            destino = Tarefas(raiz / "destino.db")
            backup.restaurar(destino, arquivo)
            self.assertEqual(destino.listar(), antes)

    def test_exportacao_de_duplicatas_legadas_preserva_backup_existente(self):
        with TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            repo = Tarefas(raiz / "tarefas.db")
            repo.criar("Primeiro", 0, "", None, None, "123", "", "")
            arquivo = raiz / "backup.json"
            backup.exportar(repo, arquivo)
            copia_anterior = arquivo.read_bytes()

            with sqlite3.connect(repo.caminho) as conexao:
                conexao.execute(
                    "INSERT INTO tarefas (titulo, prioridade, numero_chamado) VALUES (?, ?, ?)",
                    ("Segundo legado", 1, "00123"),
                )
            with self.assertRaisesRegex(ChamadoDuplicado, "#123"):
                backup.exportar(repo, arquivo)
            self.assertEqual(arquivo.read_bytes(), copia_anterior)
            self.assertEqual(len(repo.listar()), 2)
            self.assertEqual({p.name for p in raiz.iterdir()}, {"tarefas.db", "backup.json"})
