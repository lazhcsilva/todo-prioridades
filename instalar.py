#!/usr/bin/python3
from pathlib import Path
import sys


def argumento_desktop(valor):
    valor = valor.replace("%", "%%")
    escapado = "".join("\\" + char if char in '\\"$`' else char for char in valor)
    return f'"{escapado}"'


def instalar():
    if sys.version_info < (3, 9):
        raise SystemExit("A instalação requer Python 3.9 ou superior.")

    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk
    except (ImportError, ValueError) as erro:
        raise SystemExit(f"Instale o PyGObject e o GTK 3 conforme o README. {erro}") from erro

    projeto = Path(__file__).resolve().parent
    aplicativo = projeto / "app.py"
    icone = projeto / "assets" / "icone.png"
    for arquivo in (aplicativo, icone):
        if not arquivo.is_file():
            raise SystemExit(f"Arquivo ausente. Baixe o projeto completo: {arquivo}")

    pasta = Path(GLib.get_user_data_dir()) / "applications"
    atalho = pasta / "io.github.TodoPrioridades.desktop"
    entrada = GLib.KeyFile()
    grupo = "Desktop Entry"
    entrada.set_string(grupo, "Type", "Application")
    entrada.set_string(grupo, "Name", "Tarefas por prioridade")
    entrada.set_string(grupo, "Comment", "Organize seus cards por prioridade")
    entrada.set_string(grupo, "Exec", " ".join(
        argumento_desktop(caminho) for caminho in (sys.executable, str(aplicativo))
    ))
    entrada.set_string(grupo, "Icon", str(icone))
    entrada.set_boolean(grupo, "Terminal", False)
    entrada.set_string_list(grupo, "Categories", ["Office", "ProjectManagement"])
    entrada.set_boolean(grupo, "StartupNotify", True)
    try:
        pasta.mkdir(parents=True, exist_ok=True)
        conteudo, _ = entrada.to_data()
        GLib.file_set_contents(str(atalho), conteudo.encode("utf-8"))
    except (OSError, GLib.Error) as erro:
        raise SystemExit(f"Falha ao salvar o atalho: {erro}") from erro
    print(f"Atalho instalado: {atalho}")
    print("Abra “Tarefas por prioridade” no menu de aplicativos.")


if __name__ == "__main__":
    instalar()
