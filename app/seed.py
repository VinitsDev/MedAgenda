"""Massa de dados para testes e demonstração (somente desenvolvimento).

Comandos:
  flask --app run seed-dados     cria a massa de dados
  flask --app run seed-limpar    remove somente o que o seed criou

Atenção: grava direto nos models, SEM passar pelos services, porque precisa de
datas no passado (histórico), que o sistema, de propósito, não deixa criar.
Tudo que o seed cria é identificável e removível:
  - usuários com e-mail terminando em @seed.medagenda.test
  - pacientes com CPF começando em 999
  - profissionais com registro começando em "CRM-SP 90"
"""
import random
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, time, timedelta

import click
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from app.extensions import db
from app.models import (
    Agendamento,
    Disponibilidade,
    Especialidade,
    Paciente,
    Papel,
    Profissional,
    StatusAgendamento,
    StatusDisponibilidade,
    Usuario,
    profissional_especialidade,
)

SENHA = "senha12345"
DOMINIO = "@seed.medagenda.test"
PREFIXO_REGISTRO = "CRM-SP 90"
PREFIXO_CPF = "999"
N_PACIENTES = 60
N_CONTAS = 42  # os primeiros pacientes têm conta de acesso; os demais, não
JANELA_PASSADO = 14  # dias para trás (histórico)
JANELA_FUTURO = 21   # dias para frente (agenda aberta)

AGENDADO = StatusAgendamento.AGENDADO
CANCELADO = StatusAgendamento.CANCELADO
REMARCADO = StatusAgendamento.REMARCADO
CONCLUIDO = StatusAgendamento.CONCLUIDO
ATIVOS = (AGENDADO, CONCLUIDO)

MANHA = (time(8, 0), time(12, 0))
TARDE = (time(13, 0), time(17, 0))

ESPECIALIDADES = [
    "Clínica Geral", "Cardiologia", "Dermatologia", "Pediatria", "Ortopedia",
    "Ginecologia", "Oftalmologia", "Neurologia", "Psiquiatria", "Endocrinologia",
    "Otorrinolaringologia", "Urologia",
]

# (nome, especialidades, duração em min, dias da semana [0=seg], turnos)
PROFISSIONAIS = [
    ("Dr. Rafael Almeida", ["Clínica Geral"], 30, (0, 1, 2, 3, 4), [MANHA]),
    ("Dra. Camila Ferreira", ["Cardiologia", "Clínica Geral"], 30, (0, 2, 4), [TARDE]),
    ("Dr. Bruno Carvalho", ["Ortopedia"], 30, (1, 3), [MANHA]),
    ("Dra. Juliana Martins", ["Pediatria"], 20, (0, 1, 2, 3), [MANHA]),
    ("Dra. Fernanda Lopes", ["Dermatologia"], 30, (1, 3, 4), [TARDE]),
    ("Dr. Marcelo Ribeiro", ["Neurologia"], 60, (0, 2), [MANHA]),
    ("Dra. Patrícia Gomes", ["Ginecologia"], 30, (0, 2, 4), [TARDE]),
    ("Dr. Eduardo Nunes", ["Oftalmologia"], 20, (1, 3), [TARDE]),
    ("Dra. Larissa Barbosa", ["Psiquiatria"], 60, (0, 1, 3), [TARDE]),
    ("Dr. André Teixeira", ["Endocrinologia", "Clínica Geral"], 30, (2, 4), [MANHA]),
    ("Dra. Renata Costa", ["Otorrinolaringologia"], 30, (0, 3), [MANHA]),
    ("Dr. Gustavo Pinto", ["Urologia", "Ortopedia"], 30, (1, 4), [TARDE]),
]

PRIMEIROS = [
    "Ana", "Bruno", "Carlos", "Daniela", "Eduardo", "Fernanda", "Gabriel", "Helena",
    "Igor", "Juliana", "Lucas", "Mariana", "Nicolas", "Olivia", "Paulo", "Rafaela",
    "Sérgio", "Tatiana", "Vinícius", "Beatriz", "Diego", "Letícia", "Thiago", "Camila",
]
SOBRENOMES = [
    "Silva", "Souza", "Oliveira", "Santos", "Pereira", "Lima", "Costa", "Ferreira",
    "Rodrigues", "Almeida", "Nascimento", "Araújo", "Barbosa", "Ribeiro", "Martins", "Carvalho",
]


def _slug(texto):
    ascii_ = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", ".", ascii_.lower()).strip(".")


def _dv(digitos):
    soma = sum(int(d) * peso for d, peso in zip(digitos, range(len(digitos) + 1, 1, -1)))
    return str((soma * 10 % 11) % 10)


def _cpf(rng, usados):
    """CPF com dígitos verificadores válidos, prefixo 999 e sem repetir."""
    while True:
        base = PREFIXO_CPF + "".join(str(rng.randrange(10)) for _ in range(6))
        if len(set(base)) == 1:
            continue
        d1 = _dv(base)
        cpf = base + d1 + _dv(base + d1)
        if cpf not in usados:
            usados.add(cpf)
            return cpf


def _telefone(rng):
    return rng.choice(("11", "19", "41", "21", "31")) + "9" + "".join(
        str(rng.randrange(10)) for _ in range(8)
    )


def _nome_unico(rng, usados):
    while True:
        nome = f"{rng.choice(PRIMEIROS)} {rng.choice(SOBRENOMES)}"
        if rng.random() < 0.5:
            nome += f" {rng.choice(SOBRENOMES)}"
        if nome not in usados:
            usados.add(nome)
            return nome


def _sorteio(rng, opcoes):
    r = rng.random() * sum(peso for _, peso in opcoes)
    for valor, peso in opcoes:
        r -= peso
        if r <= 0:
            return valor
    return opcoes[-1][0]


def _ja_existe():
    usuario = db.session.scalar(
        select(Usuario.id).where(Usuario.email.like(f"%{DOMINIO}")).limit(1)
    )
    profissional = db.session.scalar(
        select(Profissional.id).where(Profissional.registro.like(f"{PREFIXO_REGISTRO}%")).limit(1)
    )
    return usuario is not None or profissional is not None


def popular():
    if _ja_existe():
        raise click.ClickException(
            "Já existe massa de dados no banco. Rode 'seed-limpar' antes de criar de novo."
        )

    rng = random.Random(42)  # semente fixa: mesma massa em todas as execuções
    agora = datetime.now()
    hoje = agora.date()
    hash_senha = generate_password_hash(SENHA)  # calculado uma vez só (scrypt é lento)

    # 1. Especialidades (reaproveita as que já existem, ignorando maiúsculas)
    existentes = {e.nome.lower(): e for e in db.session.scalars(select(Especialidade))}
    especialidades, novas = {}, 0
    for nome in ESPECIALIDADES:
        esp = existentes.get(nome.lower())
        if esp is None:
            esp = Especialidade(nome=nome)
            db.session.add(esp)
            novas += 1
        especialidades[nome] = esp

    # 2. Profissionais
    profissionais = []
    for i, (nome, esps, _, _, _) in enumerate(PROFISSIONAIS, start=1):
        prof = Profissional(
            nome=nome,
            registro=f"{PREFIXO_REGISTRO}{i:04d}",
            telefone=_telefone(rng),
        )
        prof.especialidades = [especialidades[e] for e in esps]
        db.session.add(prof)
        profissionais.append(prof)

    # 3. Pacientes (alguns com conta de acesso) e uma recepcionista de teste
    cpfs = set(db.session.scalars(select(Paciente.cpf)))
    nomes, pacientes = set(), []
    for i in range(N_PACIENTES):
        nome = _nome_unico(rng, nomes)
        paciente = Paciente(
            nome=nome,
            cpf=_cpf(rng, cpfs),
            data_nascimento=hoje - timedelta(days=rng.randint(365 * 2, 365 * 80)),
            telefone=_telefone(rng) if rng.random() < 0.9 else None,
        )
        if i < N_CONTAS:
            usuario = Usuario(
                nome=nome,
                email=f"{_slug(nome)}.{i + 1}{DOMINIO}",
                senha_hash=hash_senha,
                papel=Papel.CLIENTE,
            )
            paciente.usuario = usuario
            db.session.add(usuario)
        db.session.add(paciente)
        pacientes.append(paciente)
    db.session.add(
        Usuario(
            nome="Recepção Teste",
            email=f"recepcao{DOMINIO}",
            senha_hash=hash_senha,
            papel=Papel.RECEPCIONISTA,
        )
    )
    db.session.flush()  # gera os ids

    # 4. Horários (disponibilidade): histórico recente + agenda aberta
    por_prof = {}
    for prof, (_, _, duracao, dias, turnos) in zip(profissionais, PROFISSIONAIS):
        passo = timedelta(minutes=duracao)
        slots = []
        for desloc in range(-JANELA_PASSADO, JANELA_FUTURO + 1):
            dia = hoje + timedelta(days=desloc)
            if dia.weekday() not in dias:
                continue
            for ini, fim in turnos:
                atual = datetime.combine(dia, ini)
                limite = datetime.combine(dia, fim)
                while atual + passo <= limite:
                    slots.append(
                        Disponibilidade(
                            profissional_id=prof.id,
                            data=dia,
                            hora_inicio=atual.time(),
                            hora_fim=(atual + passo).time(),
                            status=StatusDisponibilidade.DISPONIVEL,
                        )
                    )
                    atual += passo
        por_prof[prof.id] = slots
        db.session.add_all(slots)
    db.session.flush()

    # 5. Agendamentos, respeitando as regras: um ativo por horário e o mesmo
    #    paciente sem horários sobrepostos no mesmo dia.
    agenda = defaultdict(list)  # (paciente_id, data) -> [(inicio, fim)] ativos
    ativos = set()              # ids de horários com agendamento ativo
    contagem = defaultdict(int)

    def inicio(slot):
        return datetime.combine(slot.data, slot.hora_inicio)

    def livre(paciente, slot):
        return all(
            not (i < slot.hora_fim and f > slot.hora_inicio)
            for i, f in agenda[(paciente.id, slot.data)]
        )

    def escolher(slot):
        for _ in range(25):
            paciente = rng.choice(pacientes)
            if livre(paciente, slot):
                return paciente
        return None

    def criado_em(slot):
        if inicio(slot) > agora:
            base = agora - timedelta(days=rng.randint(0, 10), hours=rng.randint(0, 23))
        else:
            base = inicio(slot) - timedelta(days=rng.randint(1, 20), hours=rng.randint(0, 12))
        return min(base, agora).astimezone()

    def registrar(slot, paciente, status):
        db.session.add(
            Agendamento(
                disponibilidade_id=slot.id,
                paciente_id=paciente.id,
                status=status,
                data_criacao=criado_em(slot),
            )
        )
        contagem[status] += 1
        if status in ATIVOS:
            ativos.add(slot.id)
            slot.status = StatusDisponibilidade.OCUPADO
            agenda[(paciente.id, slot.data)].append((slot.hora_inicio, slot.hora_fim))

    for slots in por_prof.values():
        for pos, slot in enumerate(slots):
            if slot.id in ativos:
                continue
            passado = inicio(slot) <= agora
            if rng.random() > (0.55 if passado else 0.35):
                continue
            ativo = CONCLUIDO if passado else AGENDADO
            status = _sorteio(
                rng,
                [(CONCLUIDO, 72), (CANCELADO, 18), (REMARCADO, 10)]
                if passado
                else [(AGENDADO, 78), (CANCELADO, 12), (REMARCADO, 10)],
            )

            if status == REMARCADO:
                paciente = rng.choice(pacientes)
                candidatos = [
                    s for s in slots[pos + 1:] if s.id not in ativos and livre(paciente, s)
                ][:30]
                if not candidatos:
                    status = CANCELADO
                else:
                    destino = rng.choice(candidatos)
                    registrar(slot, paciente, REMARCADO)
                    registrar(destino, paciente, CONCLUIDO if inicio(destino) <= agora else AGENDADO)
                    continue

            if status == CANCELADO:
                paciente = rng.choice(pacientes)
                registrar(slot, paciente, CANCELADO)
                if rng.random() < 0.35:  # outro paciente aproveita o horário liberado
                    outro = escolher(slot)
                    if outro is not None and outro is not paciente:
                        registrar(slot, outro, ativo)
                continue

            paciente = escolher(slot)
            if paciente is not None:
                registrar(slot, paciente, status)

    try:
        db.session.commit()
    except IntegrityError as erro:
        db.session.rollback()
        raise click.ClickException(f"O banco recusou a massa de dados: {erro.orig}")

    total_slots = sum(len(s) for s in por_prof.values())
    total_agend = sum(contagem.values())
    vinculos = sum(len(p[1]) for p in PROFISSIONAIS)
    click.echo("Massa de dados criada:")
    click.echo(f"  especialidades novas ...... {novas} (de {len(ESPECIALIDADES)} usadas)")
    click.echo(f"  profissionais ............. {len(profissionais)} ({vinculos} vínculos com especialidades)")
    click.echo(f"  pacientes ................. {len(pacientes)} ({N_CONTAS} com conta, {len(pacientes) - N_CONTAS} sem)")
    click.echo(f"  usuários .................. {N_CONTAS + 1} ({N_CONTAS} clientes + 1 recepcionista)")
    click.echo(f"  horários .................. {total_slots}")
    click.echo(f"  agendamentos .............. {total_agend}")
    for status in (AGENDADO, CONCLUIDO, CANCELADO, REMARCADO):
        click.echo(f"      {status.name:<10} {contagem[status]}")
    total = novas + len(profissionais) + vinculos + len(pacientes) + N_CONTAS + 1 + total_slots + total_agend
    click.echo(f"  TOTAL de registros ........ {total}")
    click.echo(f"Senha de todas as contas de teste: {SENHA}")
    click.echo(f"Recepção de teste: recepcao{DOMINIO}")


def limpar():
    prof_ids = select(Profissional.id).where(Profissional.registro.like(f"{PREFIXO_REGISTRO}%"))
    slot_ids = select(Disponibilidade.id).where(Disponibilidade.profissional_id.in_(prof_ids))
    pac_ids = select(Paciente.id).where(Paciente.cpf.like(f"{PREFIXO_CPF}%"))

    def rodar(comando):
        return db.session.execute(comando).rowcount

    feitos = {
        "agendamentos": rodar(
            delete(Agendamento).where(
                or_(Agendamento.disponibilidade_id.in_(slot_ids), Agendamento.paciente_id.in_(pac_ids))
            )
        ),
        "horários": rodar(delete(Disponibilidade).where(Disponibilidade.profissional_id.in_(prof_ids))),
        "vínculos profissional-especialidade": rodar(
            delete(profissional_especialidade).where(
                profissional_especialidade.c.profissional_id.in_(prof_ids)
            )
        ),
        "profissionais": rodar(delete(Profissional).where(Profissional.registro.like(f"{PREFIXO_REGISTRO}%"))),
        "pacientes": rodar(delete(Paciente).where(Paciente.cpf.like(f"{PREFIXO_CPF}%"))),
        "usuários": rodar(delete(Usuario).where(Usuario.email.like(f"%{DOMINIO}"))),
    }
    db.session.commit()
    click.echo("Removido:")
    for nome, qtd in feitos.items():
        click.echo(f"  {nome}: {qtd}")
    click.echo("As especialidades não são removidas (podem estar em uso por cadastros reais).")


def registrar_seed(app):
    @app.cli.command("seed-dados")
    def seed_dados():
        """Cria a massa de dados de teste (somente desenvolvimento)."""
        popular()

    @app.cli.command("seed-limpar")
    def seed_limpar():
        """Remove a massa de dados criada pelo seed."""
        click.confirm("Remover toda a massa de dados de teste?", abort=True)
        limpar()
