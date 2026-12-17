from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from movies.models import Movie


class Profile(models.Model):
    user=models.OneToOneField(User, on_delete=models.CASCADE)
    birth_date=models.DateField(null=True, blank=True)
    receive_movie_notifications=models.BooleanField(default=True)

    def clean(self):
        super().clean()
        if self.birth_date and self.birth_date > timezone.now().date():
            raise ValidationError("Data de nascimento inválida")

    def __str__(self):
        return f"{self.user.first_name} {self.user.username}: {self.user.email}"


class Wallet(models.Model):
    profile=models.OneToOneField(Profile, on_delete=models.CASCADE, related_name="wallet")
    balance=models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))

    def add_balance(self, amount):
        if amount>0:
            self.balance+=amount
            self.save(update_fields=['balance'])
        else:
            raise ValueError("O valor para adicionar deve ser positivo.")

    def deduct_balance(self, amount):
        if amount<=0:
            raise ValueError("O valor para deduzir deve ser positivo.")
        if self.balance<amount:
            raise ValueError("Saldo insuficiente.")
        self.balance-=amount
        self.save(update_fields=['balance'])

    def __str__(self):
        return f"Wallet de {self.profile.user.username} - Saldo: {self.balance}"


class PaymentCard(models.Model):
    """Base dos cartões. Por segurança só guardamos os 4 últimos dígitos e nunca o CVV:
    num sistema real o número completo ficaria com o gateway de pagamento (tokenização)."""
    card_holder=models.CharField(max_length=100)
    last4=models.CharField(max_length=4)
    expiration_date=models.DateField()

    class Meta:
        abstract=True

    @property
    def is_expired(self):
        return self.expiration_date < timezone.now().date()

    @property
    def masked_number(self):
        return f"•••• {self.last4}"


class CreditCard(PaymentCard):
    wallet=models.ForeignKey(Wallet, on_delete=models.CASCADE, related_name="credit_cards")

    def __str__(self):
        return f"Cartão de Crédito - {self.card_holder} - Final {self.last4}"


class DebitCard(PaymentCard):
    wallet=models.ForeignKey(Wallet, on_delete=models.CASCADE, related_name="debit_cards")

    def __str__(self):
        return f"Cartão de Débito - {self.card_holder} - Final {self.last4}"


class Review(models.Model):
    RATE_CHOICES=[(i, i) for i in range(1, 11)]

    profile=models.ForeignKey(Profile, on_delete=models.CASCADE)
    movie=models.ForeignKey(Movie, on_delete=models.CASCADE)
    rate=models.PositiveBigIntegerField(choices=RATE_CHOICES)
    comment=models.CharField(max_length=500)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)

    class Meta:
        unique_together=('movie','profile')

    def clean(self):
        if Review.objects.filter(movie=self.movie, profile=self.profile).exclude(id=self.id).exists():
            raise ValidationError("Voce já avaliou esse filme")
        super().clean()

    def __str__(self):
        return f"{self.profile} - {self.movie}"
