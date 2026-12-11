from urllib.parse import urlsplit

URL_CHAMADO_REDMINE = "https://redmine.gruporas.com.br/issues/"

STATUS_REDMINE = (
    "Novo", "Em Andamento", "Pausado", "Aguardando Informação",
    "Retornando Informação", "Rejeitado", "Pronto para Homologação", "Homologado",
    "Concluído/Em Produção", "Validado",
)


def numero_chamado_valido(numero):
    return numero.isascii() and numero.isdecimal() and bool(numero.strip("0"))


def chamado_do_titulo(titulo):
    numero = titulo.removeprefix("#")
    return numero if numero_chamado_valido(numero) else ""


def validar_chamado(numero, link):
    if not isinstance(numero, str) or (numero and not numero_chamado_valido(numero)):
        raise ValueError("Informe um número de chamado positivo.")
    if not isinstance(link, str):
        raise ValueError("Informe um link HTTP ou HTTPS válido.")
    if not link:
        return
    try:
        url = urlsplit(link)
        if (url.scheme in ("http", "https") and url.hostname and url.username is None
                and url.port != 0 and not any(c.isspace() or ord(c) < 32 for c in link)
                and "\\" not in link):
            return
    except ValueError:
        pass
    raise ValueError("Informe um link HTTP ou HTTPS válido, sem credenciais.")


def link_do_chamado(numero):
    if not numero_chamado_valido(numero):
        raise ValueError("Informe um número de chamado positivo.")
    return URL_CHAMADO_REDMINE + numero


def dados_do_chamado(titulo, numero, link):
    numero = chamado_do_titulo(titulo) or numero.strip().removeprefix("#")
    return numero, link_do_chamado(numero) if numero else link


def numero_do_card(titulo, numero, link):
    if numero_chamado_valido(numero):
        return numero
    sufixo = link.removeprefix(URL_CHAMADO_REDMINE)
    if link.startswith(URL_CHAMADO_REDMINE) and numero_chamado_valido(sufixo):
        return sufixo
    return chamado_do_titulo(titulo)


def identidade_chamado(titulo, numero, link):
    return numero_do_card(titulo, numero, link).lstrip("0")
