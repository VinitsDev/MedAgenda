"""Páginas de erro HTTP com o visual do sistema."""
from flask import render_template

MENSAGENS = {
    400: ("Requisição inválida", "O formulário expirou ou é inválido. Volte, recarregue a página e tente de novo."),
    403: ("Acesso negado", "Você não tem permissão para acessar esta página."),
    404: ("Página não encontrada", "O endereço não existe ou o registro não foi encontrado."),
}


def registrar_erros(app):
    def _renderizar(erro):
        codigo = getattr(erro, "code", 400)
        titulo, mensagem = MENSAGENS.get(codigo, MENSAGENS[400])
        return render_template(
            "erro.html", codigo=codigo, titulo=titulo, mensagem=mensagem
        ), codigo

    for codigo in MENSAGENS:
        app.register_error_handler(codigo, _renderizar)