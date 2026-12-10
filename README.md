# Tarefas por prioridade

Aplicativo desktop Linux em Python e GTK 3. Crie, edite, conclua, reabra e exclua cards. Cada card tem título, descrição opcional, prioridade de 1 a 3 e data de criação preenchida automaticamente. Os cards pendentes vêm primeiro, com a prioridade 1 no topo. Use os filtros para selecionar o status e a prioridade. Cards de versões anteriores exibem a data como não registrada.

## Executar

Na pasta do projeto, em uma sessão gráfica Linux:

```bash
/usr/bin/python3 app.py
```

O aplicativo requer Python 3, PyGObject e GTK 3. Em Debian e Ubuntu, os pacotes correspondentes são `python3`, `python3-gi` e `gir1.2-gtk-3.0`.

O banco SQLite fica em `$XDG_DATA_HOME/todo-prioridades/tarefas.sqlite3`, normalmente em `~/.local/share/todo-prioridades/tarefas.sqlite3`.
