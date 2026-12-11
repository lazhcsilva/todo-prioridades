#!/usr/bin/python3
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk

from interface import Janela
from repositorio import Tarefas


def ativar(aplicativo):
    janela = aplicativo.get_active_window()
    if janela is None:
        pasta = Path(GLib.get_user_data_dir()) / "todo-prioridades"
        pasta.mkdir(parents=True, exist_ok=True)
        janela = Janela(aplicativo, Tarefas(pasta / "tarefas.sqlite3"))
        icone = Path(__file__).resolve().parent / "assets" / "icone.png"
        janela.set_icon_from_file(str(icone))
        janela.show_all()
    janela.present()


if __name__ == "__main__":
    aplicativo = Gtk.Application(
        application_id="io.github.TodoPrioridades",
        flags=Gio.ApplicationFlags.FLAGS_NONE
    )
    aplicativo.connect("activate", ativar)
    raise SystemExit(aplicativo.run())
