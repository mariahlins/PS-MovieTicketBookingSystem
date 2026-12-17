from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.utils import timezone

from sessoes.models import Session
from users.models import Profile, Wallet


class Coupon(models.Model):
    code=models.CharField(max_length=30, unique=True)
    discount=models.DecimalField(
        max_digits=5, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('100'))],
        help_text="Percentual de desconto (ex.: 10 = 10%)",
    )
    active=models.BooleanField(default=True)
    validFrom=models.DateTimeField()
    validUntil=models.DateTimeField()

    def clean(self):
        super().clean()
        if self.validFrom and self.validUntil and self.validUntil <= self.validFrom:
            raise ValidationError("A data final do cupom deve ser depois da inicial.")

    def is_valid(self):
        now=timezone.now()
        return self.active and self.validFrom <= now <= self.validUntil

    @classmethod
    def get_valid(cls, code):
        """Devolve o cupom pelo código ou levanta ValidationError com o motivo."""
        try:
            coupon=cls.objects.get(code__iexact=code.strip())
        except cls.DoesNotExist:
            raise ValidationError("Cupom não encontrado.")
        if not coupon.is_valid():
            raise ValidationError("O cupom está inválido ou expirado.")
        return coupon

    def __str__(self):
        return f"{self.code} - {self.discount}%"


class Ticket(models.Model):
    TICKET_STATUS=[
        ('DONE', 'Concluído'),
        ('PENDING', 'Pendente'),
        ('CANCELLED', 'Cancelado'),
        ('FREE', 'Livre'),
    ]

    TICKET_TYPES=[
        ('NORMAL', 'Normal'),
        ('MEIA', 'Meia Entrada'),
        ('IDOSO', 'Idoso'),
    ]

    #quanto de cada tipo de ingresso se paga sobre o preço da sessão
    TYPE_MULTIPLIERS={
        'NORMAL': Decimal('1'),
        'MEIA': Decimal('0.5'),
        'IDOSO': Decimal('0.6'),
    }

    session=models.ForeignKey(Session, on_delete=models.CASCADE)
    user=models.ForeignKey(Profile, on_delete=models.CASCADE, null=True, blank=True)
    status=models.CharField(max_length=10, choices=TICKET_STATUS, default='FREE')
    seatNumber=models.PositiveIntegerField()
    ticketType=models.CharField(max_length=6, choices=TICKET_TYPES, default='NORMAL')
    price=models.DecimalField(max_digits=6, decimal_places=2)
    coupon=models.ForeignKey(Coupon, on_delete=models.SET_NULL, null=True, blank=True)
    is_reserved=models.BooleanField(default=False)
    paid=models.BooleanField(default=False)
    #momento da reserva (vazio enquanto o assento está livre)
    purchasedAt=models.DateTimeField(null=True, blank=True)
    history=models.TextField(null=True, blank=True)

    class Meta:
        constraints=[
            models.UniqueConstraint(fields=['session', 'seatNumber'], name='unique_seat_per_session'),
        ]
        ordering=['seatNumber']

    def __str__(self):
        return f"{self.session} - assento {self.seatNumber} ({self.get_status_display()})"

    # ---------- preço ----------

    def calculate_price(self, ticketType='NORMAL', coupon=None):
        """Preço sempre calculado a partir do preço da sessão, nunca do preço atual do ticket
        (assim descontos não se acumulam quando o assento é liberado e comprado de novo)."""
        if ticketType not in self.TYPE_MULTIPLIERS:
            raise ValidationError("Tipo de ingresso inválido.")
        price=self.session.price * self.TYPE_MULTIPLIERS[ticketType]
        if coupon:
            price-=price * coupon.discount / Decimal('100')
        return max(price, Decimal('0')).quantize(Decimal('0.01'))

    # ---------- reserva / expiração ----------

    @staticmethod
    def reservation_timeout():
        return timedelta(minutes=settings.TICKET_RESERVATION_MINUTES)

    @property
    def expires_at(self):
        if self.status!='PENDING' or not self.purchasedAt:
            return None
        return self.purchasedAt + self.reservation_timeout()

    @property
    def is_expired(self):
        return self.expires_at is not None and self.expires_at <= timezone.now()

    @classmethod
    def release_expired(cls):
        """Libera os assentos de reservas que não foram pagas dentro do prazo."""
        cutoff=timezone.now() - cls.reservation_timeout()
        expired=cls.objects.filter(status='PENDING', paid=False, purchasedAt__lt=cutoff)
        released=0
        for ticket in expired.select_related('session'):
            ticket._release()
            released+=1
        return released

    def reserve(self, profile, ticketType='NORMAL', coupon=None):
        if self.is_reserved:
            raise ValidationError("Assento já reservado.")
        if self.session.has_started:
            raise ValidationError("Essa sessão já começou.")

        self.price=self.calculate_price(ticketType, coupon)
        self.user=profile
        self.is_reserved=True
        self.ticketType=ticketType
        self.coupon=coupon
        self.status='PENDING'
        self.paid=False
        self.purchasedAt=timezone.now()
        self.save()

    def apply_coupon(self, coupon_code):
        """Aplica um cupom a um ticket já reservado e recalcula o preço."""
        if not coupon_code:
            raise ValidationError("Código de cupom não existente ou inválido.")
        coupon=Coupon.get_valid(coupon_code)
        self.coupon=coupon
        self.price=self.calculate_price(self.ticketType, coupon)
        self.save(update_fields=['coupon', 'price'])
        return self.price

    def mark_paid(self):
        self.paid=True
        self.status='DONE'
        self.save(update_fields=['paid', 'status'])

    def _release(self):
        #volta o assento ao estado inicial, com o preço cheio da sessão
        self.user=None
        self.status='FREE'
        self.is_reserved=False
        self.paid=False
        self.coupon=None
        self.ticketType='NORMAL'
        self.price=self.session.price
        self.purchasedAt=None
        self.save()

    def cancel(self):
        """Cancela a reserva. Se já estava pago, devolve o valor para a carteira do cliente."""
        if not self.is_reserved:
            raise ValueError("O ticket não pode ser cancelado.")
        if self.session.has_started:
            raise ValueError("Não é possível cancelar depois que a sessão começou.")

        with transaction.atomic():
            refunded=Decimal('0')
            if self.paid:
                refunded=self.price
                wallet=Wallet.objects.select_for_update().get(profile=self.user)
                wallet.add_balance(refunded)
                self.payment_set.filter(status='COMPLETED').update(status='REFUNDED')
                Payment.objects.create(
                    ticket=self,
                    profile=self.user,
                    amount=refunded,
                    payMethod='WALLET',
                    kind='REFUND',
                    status='COMPLETED',
                    transactionId=Payment.new_transaction_id(),
                    paidAt=timezone.now(),
                )

            TicketCancelled.objects.create(
                original_ticket_id=self.id,
                session=self.session,
                user=self.user,
                seatNumber=self.seatNumber,
                ticketType=self.ticketType,
                price=self.price,
                refunded=refunded,
                purchasedAt=self.purchasedAt,
                cancelledAt=timezone.now(),
            )
            self._release()
        return refunded


class TicketCancelled(models.Model):
    original_ticket_id=models.PositiveIntegerField()
    session=models.ForeignKey(Session, on_delete=models.CASCADE)
    user=models.ForeignKey(Profile, on_delete=models.CASCADE)
    seatNumber=models.PositiveIntegerField()
    ticketType=models.CharField(max_length=6, choices=Ticket.TICKET_TYPES)
    price=models.DecimalField(max_digits=6, decimal_places=2)
    refunded=models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('0'))
    purchasedAt=models.DateTimeField(null=True, blank=True)
    cancelledAt=models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Ticket Cancelado - ID Original: {self.original_ticket_id}"


class Payment(models.Model):

    PAYMENT_METHODS = [
        ('WALLET', 'Carteira'),
        ('CREDIT_CARD', 'Cartão de Crédito'),
        ('DEBIT_CARD', 'Cartão de Débito'),
        ('PIX', 'PIX'),
        ('BOLETO', 'Boleto Bancário'),
    ]

    PAYMENT_STATUS_CHOICES = [
        ('PENDING', 'Pendente'),
        ('COMPLETED', 'Concluído'),
        ('FAILED', 'Falhado'),
        ('REFUNDED', 'Reembolsado'),
    ]

    PAYMENT_KINDS = [
        ('PURCHASE', 'Compra de ingresso'),
        ('RECHARGE', 'Recarga'),
        ('REFUND', 'Reembolso'),
    ]

    ticket=models.ForeignKey(Ticket, on_delete=models.SET_NULL, null=True, blank=True)
    profile=models.ForeignKey(Profile, on_delete=models.CASCADE, null=True, blank=True)
    kind=models.CharField(max_length=10, choices=PAYMENT_KINDS, default='PURCHASE')
    amount=models.DecimalField(max_digits=8, decimal_places=2)
    discount=models.DecimalField(max_digits=6, null=True, blank=True, decimal_places=2)
    payMethod=models.CharField(max_length=20, choices=PAYMENT_METHODS)
    status=models.CharField(max_length=10, choices=PAYMENT_STATUS_CHOICES, default='PENDING')
    transactionId=models.CharField(max_length=100, unique=True)
    paidAt=models.DateTimeField(null=True, blank=True)
    createdAt=models.DateTimeField(auto_now_add=True)

    @staticmethod
    def new_transaction_id():
        import uuid
        return uuid.uuid4().hex

    def __str__(self):
        who=self.profile.user.username if self.profile else '-'
        return f"{self.get_kind_display()} {self.get_status_display()} - {who} - R$ {self.amount}"
