"""Strategy: formas de pagamento.

Cada forma de pagamento é uma estratégia com a mesma interface (`pay`). A view só escolhe a
estratégia pelo código enviado no formulário; para criar uma forma nova basta uma classe nova
registrada em `PAYMENT_STRATEGIES`, sem mexer no fluxo de compra.

Os cartões e o PIX são simulados (não há gateway real): a cobrança sempre é aprovada
se o cartão existir, pertencer ao cliente e não estiver vencido.
"""
from abc import ABC, abstractmethod

from django.utils import timezone

from users.models import Wallet

from .models import Payment


class PaymentError(Exception):
    pass


class PaymentStrategy(ABC):
    method = None

    def pay(self, ticket, profile, data):
        """Cobra e registra o pagamento. Deve rodar dentro de transaction.atomic()."""
        self.charge(ticket, profile, data)
        payment = Payment.objects.create(
            ticket=ticket,
            profile=profile,
            kind='PURCHASE',
            amount=ticket.price,
            discount=(ticket.session.price - ticket.price) or None,
            payMethod=self.method,
            status='COMPLETED',
            transactionId=Payment.new_transaction_id(),
            paidAt=timezone.now(),
        )
        ticket.mark_paid()
        return payment

    @abstractmethod
    def charge(self, ticket, profile, data):
        """Levanta PaymentError se a cobrança não puder ser feita."""


class WalletPayment(PaymentStrategy):
    method = 'WALLET'

    def charge(self, ticket, profile, data):
        wallet = Wallet.objects.select_for_update().get(profile=profile)
        try:
            wallet.deduct_balance(ticket.price)
        except ValueError:
            raise PaymentError("Saldo insuficiente na carteira.")


class _CardPayment(PaymentStrategy):
    related_name = None
    field = None
    label = None

    def charge(self, ticket, profile, data):
        card = getattr(profile.wallet, self.related_name).filter(id=data.get(self.field)).first()
        if not card:
            raise PaymentError(f"Selecione um {self.label} cadastrado.")
        if card.is_expired:
            raise PaymentError(f"O {self.label} final {card.last4} está vencido.")


class CreditCardPayment(_CardPayment):
    method = 'CREDIT_CARD'
    related_name = 'credit_cards'
    field = 'credit_card_id'
    label = 'cartão de crédito'


class DebitCardPayment(_CardPayment):
    method = 'DEBIT_CARD'
    related_name = 'debit_cards'
    field = 'debit_card_id'
    label = 'cartão de débito'


class PixPayment(PaymentStrategy):
    method = 'PIX'

    def charge(self, ticket, profile, data):
        #PIX simulado: aprovado na hora
        return None


PAYMENT_STRATEGIES = {
    strategy.method: strategy
    for strategy in (WalletPayment, CreditCardPayment, DebitCardPayment, PixPayment)
}


def get_strategy(method):
    try:
        return PAYMENT_STRATEGIES[method]()
    except KeyError:
        raise PaymentError("Método de pagamento inválido.")
