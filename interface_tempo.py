import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from tempo import (
    AGUARDANDO, agora, duracao_texto, formatar_horario, jornada_do_texto,
    ler_horario, minutos_corridos, minutos_uteis,
)


def dialogo_com_campos(pai, titulo):
    dialogo = Gtk.Dialog(title=titulo, transient_for=pai, modal=True, default_width=460)
    campos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=16)
    dialogo.get_content_area().add(campos)
    return dialogo, campos


def campo_texto(campos, rotulo, valor="", exemplo=""):
    entrada = Gtk.Entry(text=valor, placeholder_text=exemplo, activates_default=True)
    campos.pack_start(Gtk.Label(label=rotulo, xalign=0, mnemonic_widget=entrada), False, False, 0)
    campos.pack_start(entrada, False, False, 0)
    return entrada


def configurar_jornada(janela):
    dialogo, campos = dialogo_com_campos(janela, "Jornada de trabalho")
    dialogo.add_button("Cancelar", Gtk.ResponseType.CANCEL)
    dialogo.add_button("Salvar", Gtk.ResponseType.OK)
    instrucoes = Gtk.Label(
        label=("Use uma linha por dia: seg, ter, qua, qui, sex, sáb ou dom. "
               "Separe os turnos com vírgula, como em seg 08:00-12:00, 13:00-17:00.\n"
               "Para uma exceção, use a data, como em 25/12/2026 - para um dia de folga."),
        xalign=0, wrap=True, max_width_chars=58,
    )
    campos.pack_start(instrucoes, False, False, 0)
    texto = Gtk.TextView(monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    buffer = texto.get_buffer()
    buffer.set_text(janela.tarefas.historico.jornada())
    rolagem = Gtk.ScrolledWindow(min_content_height=180, shadow_type=Gtk.ShadowType.IN)
    rolagem.add(texto)
    campos.pack_start(rolagem, True, True, 0)
    campos.show_all()
    while dialogo.run() == Gtk.ResponseType.OK:
        if janela.salvar(janela.tarefas.historico.salvar_jornada,
                         buffer.get_text(*buffer.get_bounds(), False).strip(), pai=dialogo):
            break
    dialogo.destroy()


def resumo_periodo(periodo, jornada, instante):
    fim = periodo.fim or instante
    corrido = duracao_texto(minutos_corridos(periodo.inicio, fim))
    rotulo = "Sessão de trabalho" if periodo.tipo == "trabalho" else periodo.status
    if periodo.pessoa:
        rotulo += f" · {periodo.pessoa}"
    intervalo = f"{formatar_horario(periodo.inicio)} → "
    intervalo += formatar_horario(periodo.fim) if periodo.fim else "Em aberto"
    if periodo.tipo == "status":
        uteis = duracao_texto(minutos_uteis(periodo.inicio, fim, jornada))
        corrido += f" corridos · {uteis} úteis pela sua jornada"
    return f"{rotulo}\n{intervalo}\n{corrido}"


def editar_periodo(janela, pai, card, tipo, periodo=None):
    dialogo, campos = dialogo_com_campos(pai, "Editar registro" if periodo else "Registrar tempo")
    dialogo.add_button("Cancelar", Gtk.ResponseType.CANCEL)
    dialogo.add_button("Salvar", Gtk.ResponseType.OK)
    dialogo.set_default_response(Gtk.ResponseType.OK)
    instante = agora()
    status = periodo.status if periodo else (AGUARDANDO if tipo == "status" else "")
    inicio = campo_texto(campos, "Início", formatar_horario(periodo.inicio if periodo else instante))
    fim = campo_texto(campos, "Término (em branco para deixar em aberto)",
                      formatar_horario(periodo.fim) if periodo and periodo.fim else "",
                      "DD/MM/AAAA HH:MM")
    pessoa = None
    if status == AGUARDANDO:
        pessoa = campo_texto(campos, "Aguardando informação de (opcional)", periodo.pessoa if periodo else "")
        pessoa.set_max_length(180)
    campos.show_all()
    alterou = False
    while dialogo.run() == Gtk.ResponseType.OK:
        try:
            inicio_iso = ler_horario(inicio.get_text())
            fim_iso = ler_horario(fim.get_text()) if fim.get_text().strip() else None
        except ValueError:
            janela.avisar("Horário inválido.", "Use DD/MM/AAAA HH:MM.", Gtk.MessageType.WARNING, pai=dialogo)
            continue
        alterou = janela.salvar(
            janela.tarefas.historico.salvar_periodo, card.id, tipo, status,
            pessoa.get_text().strip() if pessoa else "", inicio_iso, fim_iso,
            periodo.id if periodo else None, pai=dialogo,
        )
        if alterou:
            break
    dialogo.destroy()
    return alterou


def mostrar_historico(janela, card):
    titulo = f"Histórico · {card.titulo}"
    dialogo, campos = dialogo_com_campos(janela, titulo)
    dialogo.set_default_size(580, 430)
    dialogo.add_button("Registrar sessão", 1)
    dialogo.add_button("Registrar espera", 2)
    dialogo.add_button("Fechar", Gtk.ResponseType.CLOSE)
    rolagem = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    campos.pack_start(rolagem, True, True, 0)
    lista = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    rolagem.add(lista)
    repositorio = janela.tarefas.historico
    jornada = jornada_do_texto(repositorio.jornada())

    def atualizar():
        for linha in lista.get_children():
            lista.remove(linha)
        instante = agora()
        periodos = [p for p in repositorio.listar() if p.tarefa_id == card.id]
        if not periodos:
            lista.add(Gtk.Label(label="Nenhum registro neste card.", margin=12))
        for periodo in periodos:
            linha = Gtk.Box(spacing=8, margin=8)
            resumo = Gtk.Label(label=resumo_periodo(periodo, jornada, instante), xalign=0, wrap=True)
            linha.pack_start(resumo, True, True, 0)
            acao = Gtk.Button(label="Editar", valign=Gtk.Align.CENTER)
            acao.connect("clicked", editar_registro, periodo)
            linha.pack_end(acao, False, False, 0)
            lista.add(linha)
        lista.show_all()

    def editar_registro(_botao, periodo):
        if editar_periodo(janela, dialogo, card, periodo.tipo, periodo):
            atualizar()

    campos.show_all()
    atualizar()
    while True:
        resposta = dialogo.run()
        if resposta not in (1, 2):
            break
        tipo = "trabalho" if resposta == 1 else "status"
        if editar_periodo(janela, dialogo, card, tipo):
            atualizar()
    dialogo.destroy()
