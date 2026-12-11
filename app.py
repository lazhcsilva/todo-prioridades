#!/usr/bin/python3
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk

from config_local import ConfiguracaoLocal, carregar
from interface import Janela
from repositorio import Tarefas


def ativar(aplicativo):
    janela = aplicativo.get_active_window()
    if janela is None:
        pasta = Path(GLib.get_user_data_dir()) / "todo-prioridades"
        banco = pasta / "tarefas.sqlite3"
        if pasta.is_symlink() or banco.is_symlink():
            raise OSError("O diretório de tarefas e o banco devem ser arquivos locais, sem links simbólicos.")
        pasta.mkdir(mode=0o700, parents=True, exist_ok=True)
        pasta.chmod(0o700)
        tarefas = Tarefas(banco)
        banco.chmod(0o600)
        caminho_config = Path(GLib.get_user_config_dir()) / "todo-prioridades" / "clientes.json"
        erro_config = None
        try:
            configuracao = carregar(caminho_config)
        except (OSError, ValueError) as erro:
            erro_config = str(erro)
            configuracao = ConfiguracaoLocal()
        janela = Janela(aplicativo, tarefas, configuracao)
        icone = Path(__file__).resolve().parent / "assets" / "icone.png"
        janela.set_icon_from_file(str(icone))
        janela.show_all()
        if erro_config:
            janela.avisar("Falha ao ler a configuração de clientes.", erro_config, Gtk.MessageType.WARNING)
    janela.present()


if __name__ == "__main__":
    aplicativo = Gtk.Application(
        application_id="io.github.TodoPrioridades",
        flags=Gio.ApplicationFlags.FLAGS_NONE
    )
    aplicativo.connect("activate", ativar)
    raise SystemExit(aplicativo.run())
