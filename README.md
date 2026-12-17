# Movie Ticket Booking System

## Project Overview
Este projeto é um Sistema de Reserva de Ingressos de Cinema abrangente desenvolvido como projeto para matéria de Projeto de Software. O sistema permite que os usuários naveguem por filmes, selecionem assentos e comprem ingressos online, junto com recursos adicionais como avaliações, descontos.

## Features

### 1. User Account Management

### 2. Cinema and Movie Listings

### 3. Real-Time Seat Availability

### 4. Payment Processing

### 5. Booking History and Cancellations

### 6. Promotions and Discounts

### 7. Mobile Ticketing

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
python manage.py createsuperuser
python manage.py runserver
```

Acesse http://localhost:8000. Entre com o superusuário para gerenciar cinemas, filmes,
sessões e cupons, ou crie uma conta comum para comprar ingressos.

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
