from django import forms

from .models import Coupon, Ticket


class TicketForm(forms.Form):
    ticketType = forms.ChoiceField(
        choices=Ticket.TICKET_TYPES, label='Tipo de ingresso',
        widget=forms.RadioSelect,
        initial='NORMAL',
    )
    coupon_code = forms.CharField(
        max_length=30,
        required=False,
        label="Código do cupom",
        widget=forms.TextInput(attrs={'placeholder': 'Opcional'})
    )

    def clean_coupon_code(self):
        code = self.cleaned_data.get('coupon_code', '').strip()
        if not code:
            return None
        #devolve o objeto Coupon (ou erro com o motivo)
        return Coupon.get_valid(code)


class CouponForm(forms.ModelForm):
    validFrom = forms.DateTimeField(
        label="Válido a partir de",
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
    )
    validUntil = forms.DateTimeField(
        label="Válido até",
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
    )

    class Meta:
        model = Coupon
        fields = ['code', 'discount', 'active', 'validFrom', 'validUntil']
        labels = {'code': 'Código', 'discount': 'Desconto (%)', 'active': 'Ativo'}

    def clean_code(self):
        code = self.cleaned_data['code'].strip().upper()
        if Coupon.objects.filter(code__iexact=code).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Já existe um cupom com esse código.")
        return code


class PaymentForm(forms.Form):
    payment_method = forms.ChoiceField(
        label='Forma de pagamento',
        choices=[
            ('WALLET', 'Carteira'),
            ('CREDIT_CARD', 'Cartão de crédito'),
            ('DEBIT_CARD', 'Cartão de débito'),
            ('PIX', 'PIX'),
        ],
        widget=forms.RadioSelect,
    )
    credit_card_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    debit_card_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
