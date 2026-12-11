from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import backup
from repositorio import Tarefas
from tempo import AGUARDANDO, JORNADA_PADRAO, jornada_do_texto, minutos_corridos, minutos_uteis


class JornadaTest(unittest.TestCase):
    def test_fim_de_semana_almoco_e_excecao(self):
        inicio, fim = "2026-12-11T16:00", "2026-12-14T10:00"
        jornada = jornada_do_texto(JORNADA_PADRAO)
        self.assertEqual(minutos_corridos(inicio, fim), 66 * 60)
        self.assertEqual(minutos_uteis(inicio, fim, jornada), 180)
        self.assertEqual(minutos_uteis("2026-12-11T11:00", "2026-12-11T14:00", jornada), 120)
        folga = jornada_do_texto(JORNADA_PADRAO + "\n14/12/2026 -")
        self.assertEqual(minutos_uteis(inicio, fim, folga), 60)

    def test_turnos_sobrepostos_sao_rejeitados(self):
        with self.assertRaises(ValueError):
            jornada_do_texto("seg 08:00-13:00, 12:00-17:00")


class HistoricoTest(unittest.TestCase):
    def test_cronometro_unico_e_edicao_da_sessao(self):
        with TemporaryDirectory() as pasta:
            repo = Tarefas(Path(pasta) / "teste.db")
            for titulo in ("Um", "Dois"):
                repo.criar(titulo, 0, "", None, None, "", "", "")
            repo.historico.alternar_trabalho(1, "2026-12-10T08:00")
            repo.historico.alternar_trabalho(2, "2026-12-10T08:35")
            ativo, anterior = repo.historico.listar()
            self.assertEqual((ativo.tarefa_id, ativo.fim, anterior.fim), (2, None, "2026-12-10T08:35"))
            with patch("historico.agora", return_value="2026-12-10T12:00"):
                repo.historico.salvar_periodo(1, "trabalho", "", "", anterior.inicio, "2026-12-10T08:20", anterior.id)
            self.assertEqual(repo.historico.listar()[1].fim, "2026-12-10T08:20")
            with patch("repositorio.agora", return_value="2026-12-10T09:00"):
                repo.alterar_conclusao(2, True)
            self.assertEqual(repo.historico.listar()[0].fim, "2026-12-10T09:00")

    def test_espera_e_status_distintos_do_trabalho_e_preservados_no_backup(self):
        with TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            repo = Tarefas(raiz / "teste.db")
            with patch("repositorio.agora", return_value="2026-12-11T16:00"):
                repo.criar("Chamado", 0, "", None, None, "123", "", AGUARDANDO, "Maria")
            with patch("repositorio.agora", return_value="2026-12-14T10:00"):
                repo.editar(1, "Chamado", 0, "", None, None, "123", "", "Homologado")
            atual, espera = repo.historico.listar()
            self.assertEqual((atual.status, atual.fim), ("Homologado", None))
            self.assertEqual((espera.pessoa, espera.fim), ("Maria", "2026-12-14T10:00"))
            jornada = JORNADA_PADRAO + "\n14/12/2026 -"
            repo.historico.salvar_jornada(jornada)
            arquivo = raiz / "backup.json"
            backup.exportar(repo, arquivo)
            destino = Tarefas(raiz / "restaurado.db")
            backup.restaurar(destino, arquivo)
            self.assertEqual(destino.dados_backup(), repo.dados_backup())
            destino.excluir(1)
            self.assertEqual(destino.historico.listar(), [])
