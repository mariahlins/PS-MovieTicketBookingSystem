# CinePass · Movie Ticket Booking System

![Testes](https://github.com/mariahlins/PS-MovieTicketBookingSystem/actions/workflows/tests.yml/badge.svg)

## Visão geral
Este projeto é um Sistema de Reserva de Ingressos de Cinema abrangente desenvolvido como projeto para matéria de Projeto de Software. O sistema permite que os usuários naveguem por f## Funcionalidades

| # | Funcionalidade | Como está no sistema |
|---|---|---|
| 1 | Contas de usuário | Cadastro com validação de senha, perfil editável, papéis cliente / funcionário / administrador |
| 2 | Cinemas e filmes | CRUD de cinemas, salas e filmes; busca por título/diretor e filtro por gênero; página inicial com filmes em cartaz |
| 3 | Disponibilidade de assentos | Mapa de assentos da sessão (livre / ocupado / seu), com reservas vencidas liberadas automaticamente |
| 4 | Pagamento | Carteira, cartão de crédito, cartão de débito e PIX (simulados), com histórico de movimentações |
| 5 | Histórico e cancelamento | Ingressos ativos, histórico e cancelados; cancelar ingresso pago reembolsa a carteira |
| 6 | Promoções e descontos | Meia-entrada, idoso e cupons com validade |
| 7 | Ingresso no celular | Página do ingresso com QR code |
| 8 | Notificações | E-mail de confirmação com QR code e aviso de filme novo (opcional por usuário) |
| 9 | Avaliações | Nota de 1 a 10 e comentário, só para quem tem ingresso pago; média exibida no filme |
| 10 | Escolha de assento e compra | Reserva com tipo de ingresso e cupom, travando o assento até o pagamento |

cketing

### 8. Notification and Alerts

### 9. Customer Reviews and Ratings

### 10. Seat Selection and Booking

## Design Patterns

### Template Method - Reserva de Ticket (`tickets/reservation.py`)
`TicketReservationTemplate.process()` fixa a sequência da reserva: libera reservas vencidas, valida o
formulário, trava o assento no banco (`select_for_update`, evitando que duas pessoas reservem o mesmo
lugar), confere disponibilidade, define tipo de ingresso e cupom, reserva e segue para o pagamento.
As subclasses (`DefaultTicketReservation`) implementam as etapas variáveis: `get_ticket_type`,
`get_coupon`, `reserve_ticket` e o gancho `after_reservation`.

### Strategy - Método de Pagamento (`tickets/payments.py`)
Cada forma de pagamento (carteira, cartão de crédito, cartão de débito, PIX) é uma estratégia com a
mesma interface `pay()`. A view só escolhe a estratégia pelo código enviado; uma forma nova é uma classe
nova registrada em `PAYMENT_STRATEGIES`. Cartões e PIX são simulados (não há gateway real).

### Observer - Notificação de compra de ticket (`tickets/observers.py`)
Depois que o pagamento é gravado (`transaction.on_commit`), o `Subject` avisa os observadores
registrados. O `TicketEmailObserver` envia o e-mail de confirmação com o QR code do ingresso. Uma falha
de e-mail é registrada no log e não desfaz o pagamento.

## Regras de negócio

- O preço é sempre calculado a partir do preço da sessão: Normal 100%, Meia 50%, Idoso 60%, e o cupom
  (%) é aplicado em cima disso.
- Uma reserva não paga segura o assento por `TICKET_RESERVATION_MINUTES` (padrão 10 min); depois o
  assento volta a ficar livre.
- Cancelar um ingresso pago devolve o valor para a carteira do cliente. Não é possível cancelar nem
  comprar depois que a sessão começou.
- Só o dono de um ingresso pago pode avaliar o filme (uma avaliação por filme).
- Cartões: guardamos só os 4 últimos dígitos e a validade; o CVV nunca é pedido nem armazenado.
- Perfis de acesso: cliente; funcionário (`is_staff`: cinemas, filmes, sessões e cupons);
  administrador (`is_superuser`: também gerencia usuários).

## Instalação

Requer Python 3.12+.

```bash
git clone https://github.com/mariahlins/PS-MovieTicketBookingSystem.git
cd PS-MovieTicketBookingSystem

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
python manage.py migrate
python manage.py seed_demo       # opcional: dados de exemplo
python manage.py runserver
```

Acesse http://localhost:8000.

O `seed_demo` cria 5 filmes, 2 cinemas, sessões para os próximos 7 dias, o cupom `BEMVINDO10` e três
contas com a senha `cinepass123`: `admin` (administrador), `funcionario` (staff) e `cliente` (com R$ 100
na carteira). São contas só para demonstração: não use em produção. Sem o seed, crie um administrador
com `python manage.py createsuperuser`.

### Configuração (`.env`)

| Variável | Para quê |
|---|---|
| `DJANGO_SECRET_KEY` | Obrigatória quando `DJANGO_DEBUG=False` |
| `DJANGO_DEBUG` | `True` em desenvolvimento |
| `DJANGO_ALLOWED_HOSTS` | Hosts separados por vírgula |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | SMTP (ex.: senha de app do Gmail). Sem senha, os e-mails aparecem no terminal |
| `TICKET_RESERVATION_MINUTES` | Quanto tempo uma reserva não paga segura o assento |

### Testes

```bash
python manage.py test
```
