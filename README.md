# MedAgenda

Aplicação web para gerenciar um consultório médico: cadastro de pacientes e profissionais, disponibilidade de horários e agendamento de consultas, com autenticação e dois perfis de acesso.

## Funcionalidades

**Cliente** (cria a própria conta pela tela pública)
- Consulta os profissionais e os horários livres, com filtro por profissional, especialidade e data
- Agenda, remarca e cancela as próprias consultas
- Acompanha o histórico dos próprios agendamentos
- Consulta e atualiza o próprio cadastro

**Recepcionista** (administrador)
- Cadastra e edita pacientes, com busca por nome ou CPF
- Cadastra e edita profissionais e especialidades, com o vínculo N:N entre eles
- Gera os horários de atendimento de cada profissional
- Agenda para qualquer paciente (informando o CPF), remarca, cancela e conclui atendimentos
- Consulta todos os agendamentos, com filtro por status e busca por paciente

Os profissionais não fazem login: existem apenas como cadastro. A recepcionista nunca se cadastra pela tela pública: é criada por um comando (veja abaixo).

## Tecnologias

- Python e Flask 3.1
- Flask-SQLAlchemy / SQLAlchemy 2.1, Flask-Migrate (Alembic)
- Flask-Login (sessão) e Flask-WTF (proteção CSRF)
- PostgreSQL 18, driver `psycopg2-binary`
- HTML, Jinja2 e Bootstrap 5.3 (via CDN), com tema próprio em `app/static/css/medagenda.css`

## Arquitetura

O código segue três camadas:

```
routes (blueprints)  ->  services  ->  models
```

- **routes:** recebem a requisição, chamam o service e traduzem o resultado em tela, `flash` ou erro HTTP.
- **services:** concentram as regras de negócio e a autorização. Não importam nada do Flask. Recebem o usuário como parâmetro e sinalizam problemas com `ErroDeNegocio`, `NaoEncontrado` e `AcessoNegado`.
- **models:** entidades SQLAlchemy e constraints do banco.

### Decisões de segurança

- A autorização é conferida **no service**, e não só na rota ou no HTML. Esconder um botão é conforto; a regra real fica no service.
- Cada registro é protegido por dono (`obter`), o que evita IDOR: um cliente não abre nem altera o agendamento de outro.
- No agendamento por cliente, o CPF vindo do formulário é ignorado: o paciente é sempre o do usuário logado.
- Senhas guardadas com hash (scrypt, via Werkzeug). Logout apenas por `POST`. Todo `POST` exige token CSRF.
- O redirecionamento pós-login valida o parâmetro `next`.
- Buscas com `ilike` escapam os curingas `%` e `_`.
- A constraint do banco é a barreira final contra corrida (todo `commit` trata `IntegrityError`).

## Regras de negócio

**Disponibilidade**
- Cada linha é um horário agendável. A recepção informa dia, início, fim e duração, e o sistema gera os horários.
- Duração entre 10 e 120 minutos, no máximo 48 horários por geração, e a duração precisa dividir o intervalo.
- Não há sobreposição de horários do mesmo profissional no mesmo dia, nem horários no passado.
- Um horário só pode ser removido se nunca teve agendamento (nem cancelado).

**Agendamento**
- Criar: o horário precisa estar livre e no futuro. Agendamento e horário mudam na mesma transação, com `SELECT ... FOR UPDATE` no horário.
- Existe no máximo um agendamento ativo por horário (índice único parcial no PostgreSQL).
- O mesmo paciente não pode ter dois agendamentos ativos que se sobreponham, nem com médicos diferentes.
- Cancelar: só `AGENDADO` que ainda não começou. O horário volta a ficar disponível.
- Remarcar: só `AGENDADO` futuro, e só para outro horário **do mesmo profissional**. O agendamento antigo vira `REMARCADO` e nasce um novo `AGENDADO`.
- Concluir: só a recepção, e só depois do início do horário.
- Não há exclusão de registros: o histórico é preservado.

## Como rodar (Windows, PowerShell)

Pré-requisitos: Python, PostgreSQL e Git.

1. Clone o repositório:

```powershell
git clone https://github.com/VinitsDev/MedAgenda.git
cd MedAgenda
```

2. Crie e ative o ambiente virtual, e instale as dependências:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

3. Crie o banco `medagenda` no PostgreSQL (pelo pgAdmin ou pelo `createdb`).

4. Crie o arquivo `.env` a partir do exemplo e preencha os valores:

```powershell
Copy-Item .env.example .env
```

Variáveis principais:

| Variável | Descrição |
|---|---|
| `SECRET_KEY` | Chave secreta da aplicação (use um valor longo e aleatório) |
| `DATABASE_URL` | URL do banco, **com o driver explícito**: `postgresql+psycopg2://usuario:senha@localhost:5432/medagenda` |

Sem o `+psycopg2`, o SQLAlchemy 2.1 tenta usar o `psycopg3` e a conexão falha.

5. Aplique as migrações:

```powershell
flask --app run db upgrade
```

6. Crie a recepcionista (o comando pede os dados):

```powershell
flask --app run criar-recepcionista
```

7. Suba o servidor:

```powershell
flask --app run run --debug
```

Acesse `http://127.0.0.1:5000`. Clientes se cadastram em **Criar conta**.

8. (Opcional) Para testar com bastante informação, popule o banco com a massa de dados de teste. Veja a seção a seguir.

> O arquivo `.env` guarda a chave secreta e a senha do banco. Ele está no `.gitignore` e **nunca** deve ser commitado.

## Massa de dados para testes

Para testar busca, filtro, ordenação, paginação e relacionamentos sem cadastrar tudo à mão, o projeto traz dois comandos de desenvolvimento, definidos em `app/seed.py`.

> **Somente desenvolvimento.** O seed cria contas com senha conhecida e grava direto no banco. Nunca o execute em um ambiente de produção.

### Comandos

| Comando | O que faz |
|---|---|
| `flask --app run seed-dados` | Cria a massa de dados de teste |
| `flask --app run seed-limpar` | Remove somente o que o seed criou (pede confirmação) |

Pré-requisito: as migrações aplicadas (passo 5 de "Como rodar"). Não é preciso ter criado a recepcionista antes, porque o seed cria uma recepcionista de teste.

### O que é criado

| Tabela | Quantidade | Para testar |
|---|---|---|
| Especialidades | 12 (reaproveita as que já existem) | Filtro por especialidade |
| Profissionais | 12, com 1 ou 2 especialidades cada | Relação N:N e busca por nome |
| Pacientes | 60: 42 com conta de acesso e 18 sem | Busca por nome ou CPF, filtro "Com conta / Sem conta" |
| Usuários | 43: 42 clientes e 1 recepcionista | Login e perfis |
| Horários (disponibilidade) | cerca de 1.400 | Paginação, filtro por data e por profissional |
| Agendamentos | cerca de 600, nos quatro status | Histórico, filtro por status e busca por paciente |

No total são mais de 2.000 registros. Exemplo da saída de uma execução:

```
Massa de dados criada:
  especialidades novas ...... 10 (de 12 usadas)
  profissionais ............. 12 (15 vínculos com especialidades)
  pacientes ................. 60 (42 com conta, 18 sem)
  usuários .................. 43 (42 clientes + 1 recepcionista)
  horários .................. 1392
  agendamentos .............. 639
      AGENDADO   245
      CONCLUIDO  258
      CANCELADO  82
      REMARCADO  54
  TOTAL de registros ........ 2171
```

**Detalhes de cada grupo de dados**

- **Especialidades:** 12 nomes (Clínica Geral, Cardiologia, Dermatologia, Pediatria, Ortopedia, Ginecologia, Oftalmologia, Neurologia, Psiquiatria, Endocrinologia, Otorrinolaringologia e Urologia). Se um nome já existir no banco, ignorando maiúsculas, ele é reaproveitado em vez de duplicado. Por isso o número de especialidades *novas* varia.
- **Profissionais:** registros `CRM-SP 900001` a `CRM-SP 900012`. Dois deles têm duas especialidades, e Clínica Geral e Ortopedia aparecem em mais de um profissional, o que permite testar o relacionamento N:N. Cada um tem uma escala própria (dias da semana, manhã das 08:00 às 12:00 ou tarde das 13:00 às 17:00) e uma duração de consulta de 20, 30 ou 60 minutos.
- **Pacientes:** nomes combinando 24 primeiros nomes e 16 sobrenomes, com sobrenomes repetidos de propósito (por exemplo, buscar "Silva" devolve várias pessoas). Os CPFs têm **dígitos verificadores válidos** e começam com `999`. A data de nascimento fica entre 2 e 80 anos atrás, e cerca de 10% não têm telefone.
- **Usuários:** os 42 primeiros pacientes têm conta de cliente, com e-mail no formato `nome.sobrenome.N@seed.medagenda.test`. Existe ainda a conta `recepcao@seed.medagenda.test`, com perfil de recepcionista.
- **Horários:** de **14 dias antes a 21 dias depois** do dia em que o comando é executado, somente nos dias da escala de cada profissional. Os horários passados formam o histórico, e os futuros formam a agenda aberta.
- **Agendamentos:** metade a dois terços dos horários passados e cerca de um terço dos futuros recebem agendamento. Os status seguem proporções realistas: nos horários passados predominam os concluídos, e nos futuros predominam os agendados. Há cancelamentos, remarcações e horários cancelados que foram reaproveitados por outro paciente.

### Credenciais de teste

Todas as contas criadas pelo seed usam a senha **`senha12345`**.

- **Recepção:** `recepcao@seed.medagenda.test`
- **Clientes:** a tela de Pacientes não mostra o e-mail, então liste alguns pelo banco (pgAdmin, Query Tool no banco `medagenda`):

```sql
SELECT u.email, p.nome
FROM usuario u
JOIN paciente p ON p.usuario_id = u.id
WHERE u.email LIKE '%@seed.medagenda.test'
ORDER BY u.email
LIMIT 10;
```

### Regras que a massa respeita

Mesmo gravando fora dos services, o seed gera dados coerentes com as regras do sistema:

- No máximo um agendamento ativo (`AGENDADO` ou `CONCLUIDO`) por horário.
- Todo horário com agendamento ativo está `OCUPADO`. Os demais ficam `DISPONIVEL`.
- Nenhum paciente tem dois agendamentos ativos sobrepostos no mesmo dia, nem com médicos diferentes.
- Todo agendamento `REMARCADO` tem um novo agendamento do mesmo paciente com o mesmo profissional, em horário posterior.
- A data de criação de cada agendamento é anterior ao horário e nunca está no futuro.

### Como o seed identifica o que criou

Como o sistema não tem exclusão pela interface, o seed marca tudo o que cria:

| Dado | Marcador |
|---|---|
| Usuários | e-mail terminando em `@seed.medagenda.test` |
| Pacientes | CPF começando em `999` |
| Profissionais | registro começando em `CRM-SP 90` |
| Horários e agendamentos | pertencem a profissionais ou pacientes marcados |

### Removendo e recriando

```powershell
flask --app run seed-limpar
```

O comando pede confirmação e remove, nesta ordem: agendamentos, horários, vínculos profissional-especialidade, profissionais, pacientes e usuários do seed. Ele mostra quantos registros removeu de cada tipo.

- **As especialidades não são removidas**, porque podem estar em uso por cadastros reais.
- Agendamentos que você tenha criado à mão em **horários do seed** também são removidos, porque o horário deixa de existir.
- Rodar `seed-dados` com a massa já criada é bloqueado, com a orientação de rodar `seed-limpar` antes.

### Conferindo a massa no banco

Cada consulta abaixo deve devolver o resultado indicado. Se não bater, há um problema nos dados.

Distribuição dos agendamentos por status:

```sql
SELECT status, COUNT(*) FROM agendamento GROUP BY status ORDER BY 2 DESC;
```

Horário `OCUPADO` sem agendamento ativo (esperado: `0`):

```sql
SELECT COUNT(*) FROM disponibilidade d
WHERE d.status = 'OCUPADO'
  AND NOT EXISTS (SELECT 1 FROM agendamento a
                  WHERE a.disponibilidade_id = d.id AND a.status IN ('AGENDADO','CONCLUIDO'));
```

Agendamento ativo em horário que não está `OCUPADO` (esperado: `0`):

```sql
SELECT COUNT(*) FROM agendamento a
JOIN disponibilidade d ON d.id = a.disponibilidade_id
WHERE a.status IN ('AGENDADO','CONCLUIDO') AND d.status <> 'OCUPADO';
```

Paciente com agendamentos ativos sobrepostos no mesmo dia (esperado: nenhuma linha):

```sql
SELECT a1.id, a2.id, a1.paciente_id
FROM agendamento a1
JOIN agendamento a2 ON a2.paciente_id = a1.paciente_id AND a2.id > a1.id
JOIN disponibilidade d1 ON d1.id = a1.disponibilidade_id
JOIN disponibilidade d2 ON d2.id = a2.disponibilidade_id
WHERE a1.status IN ('AGENDADO','CONCLUIDO') AND a2.status IN ('AGENDADO','CONCLUIDO')
  AND d1.data = d2.data AND d1.hora_inicio < d2.hora_fim AND d1.hora_fim > d2.hora_inicio;
```

### Roteiro de testes com a massa

Com o servidor rodando:

1. **Pesquisa (recepção):** em **Pacientes**, busque `Silva` (vários resultados, em mais de uma página) e `999` (pacientes do seed pelo início do CPF).
2. **Filtro por status (recepção):** em **Agendamentos**, filtre por **Remarcado** e **Cancelado**, e combine com a busca pelo nome de um paciente.
3. **Filtro e paginação (qualquer perfil):** em **Horários**, filtre por uma especialidade com mais de um profissional (Clínica Geral ou Ortopedia) e por uma data de dia útil. Use **Próxima** e confira se os filtros ficam na URL.
4. **Relacionamento:** confira em **Profissionais** os médicos com duas especialidades e a página de detalhe de cada um.
5. **Perfil cliente:** entre com um e-mail da consulta acima, em uma janela anônima, e veja **Meus agendamentos** com vários status. Tente abrir `/pacientes/` e confira o erro 403.
6. **Histórico:** abra o detalhe de um agendamento concluído e de um remarcado, e confira que os botões de ação só aparecem nos agendados.

### Limitações da massa de dados

- **Não passa pelos services.** O seed grava direto nos models, porque precisa de datas no passado, que o sistema não deixa criar de propósito. Por isso ele não exercita as validações dos services, e a coerência dos dados é garantida pelo próprio script.
- **As datas são relativas ao dia da execução.** A sequência aleatória é fixa (mesma semente), mas os números de cada status podem variar um pouco conforme o dia, porque a divisão entre horários passados e futuros muda.
- **A senha é única e conhecida.** Serve só para desenvolvimento.
- Os CPFs do seed são válidos, mas cadastros antigos de teste feitos à mão podem ter CPF inválido. Isso passa a importar no dia em que o dígito verificador for validado no sistema.

## Estrutura do projeto

```
MedAgenda/
  app/
    __init__.py         create_app(): extensões, blueprints, filtros e erros
    extensions.py       db, migrate, login_manager, csrf
    decorators.py       recepcionista_required
    commands.py         comando criar-recepcionista
    seed.py             comandos seed-dados e seed-limpar (massa de dados de teste)
    formatadores.py     formatação de CPF, telefone e data
    erros_http.py       páginas de erro 400, 403 e 404
    models/             usuario, paciente, especialidade, profissional,
                        disponibilidade, agendamento, enums
    routes/             main, auth, pacientes, especialidades, profissionais,
                        disponibilidades, agendamentos
    services/           regras de negócio, validações, permissões e tempo
    templates/          Jinja2 (base.html, uma pasta por módulo)
    static/             CSS e favicon
  migrations/           migrações do banco (Flask-Migrate)
  config.py  run.py  requirements.txt  .env.example
```

## Limitações conhecidas

- O CPF é validado apenas pelo tamanho (11 dígitos), sem o dígito verificador.
- A checagem de sobreposição de horários não é atômica: duas gerações simultâneas no mesmo dia e profissional podem passar juntas. A solução definitiva é uma *exclusion constraint* no PostgreSQL.
- O conflito de horários do mesmo paciente também não é atômico em acessos simultâneos.
- Data e hora usam o fuso do servidor, que precisa ser o do consultório.
- Não existe vínculo entre o agendamento remarcado e o novo, nem o status "faltou".
- Não há campo "ativo" no profissional: sem exclusão, um profissional não pode ser desativado.
- A página de erro 500 usa a tela padrão do Flask.
- A lista de especialidades não é paginada.

## Licença

Veja o arquivo [LICENSE](LICENSE).
