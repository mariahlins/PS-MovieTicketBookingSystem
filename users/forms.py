from decimal import Decimal

from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone


def _validate_birth_date(birth_date):
    if birth_date and birth_date > timezone.now().date():
        raise ValidationError("Data de nascimento inválida")
    return birth_date


class SignUpForm(forms.ModelForm):
    first_name = forms.CharField(
        max_length=30, required=True, label='Nome',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nome'})
    )
    last_name = forms.CharField(
        max_length=30, required=True, label='Sobrenome',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Sobrenome'})
    )
    username = forms.CharField(
        max_length=30, required=True, label='Usuário',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Usuário'})
    )
    password = forms.CharField(
        label='Senha',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Senha'})
    )
    email = forms.EmailField(
        required=True, label='E-mail',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'E-mail'})
    )
    birth_date = forms.DateField(
        required=False, label='Data de nascimento',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}, format='%Y-%m-%d')
    )

    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'username', 'password', 'email', 'birth_date')

    def clean_birth_date(self):
        return _validate_birth_date(self.cleaned_data.get('birth_date'))

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Já existe uma conta com esse e-mail.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        if password:
            #usa os validadores de senha configurados em settings
            user = User(username=cleaned_data.get('username'), email=cleaned_data.get('email'))
            try:
                validate_password(password, user)
            except ValidationError as e:
                self.add_error('password', e)
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password'])
        if commit:
            #o perfil e a carteira são criados pelos signals de users/signals.py
            user.save()
            user.profile.birth_date = self.cleaned_data['birth_date']
            user.profile.save()
        return user


class SignUpFormStaff(SignUpForm):
    is_staff = forms.BooleanField(required=False, initial=True, label='Funcionário (staff)')
    is_superuser = forms.BooleanField(required=False, initial=False, label='Administrador')

    class Meta(SignUpForm.Meta):
        fields = SignUpForm.Meta.fields + ('is_staff', 'is_superuser')


class ProfileEditForm(forms.ModelForm):
    """Edição do próprio perfil (sem trocar senha aqui)."""
    birth_date = forms.DateField(
        required=False, label='Data de nascimento',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}, format='%Y-%m-%d')
    )
    receive_movie_notifications = forms.BooleanField(
        required=False, label='Receber e-mail quando houver filme novo'
    )

    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email')
        labels = {'first_name': 'Nome', 'last_name': 'Sobrenome', 'email': 'E-mail'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        profile = self.instance.profile
        self.fields['birth_date'].initial = profile.birth_date
        self.fields['receive_movie_notifications'].initial = profile.receive_movie_notifications

    def clean_birth_date(self):
        return _validate_birth_date(self.cleaned_data.get('birth_date'))

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            profile = user.profile
            profile.birth_date = self.cleaned_data['birth_date']
            profile.receive_movie_notifications = self.cleaned_data['receive_movie_notifications']
            profile.save()
        return user


class StaffEditForm(ProfileEditForm):
    """Edição de usuário pelo administrador: senha opcional e papéis."""
    password = forms.CharField(
        required=False, label='Nova senha (deixe em branco para manter)',
        widget=forms.PasswordInput
    )
    is_staff = forms.BooleanField(required=False, label='Funcionário (staff)')
    is_superuser = forms.BooleanField(required=False, label='Administrador')

    class Meta(ProfileEditForm.Meta):
        fields = ('first_name', 'last_name', 'username', 'email', 'is_staff', 'is_superuser')
        labels = {**ProfileEditForm.Meta.labels, 'username': 'Usuário'}

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get('password'):
            user.set_password(self.cleaned_data['password'])
        if commit:
            user.save()
            profile = user.profile
            profile.birth_date = self.cleaned_data['birth_date']
            profile.receive_movie_notifications = self.cleaned_data['receive_movie_notifications']
            profile.save()
        return user


def _luhn_ok(number):
    digits = [int(d) for d in number][::-1]
    total = 0
    for i, d in enumerate(digits):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


class CardForm(forms.Form):
    """Recebe o número completo só para validar; o model guarda apenas os 4 últimos dígitos.
    O CVV não é pedido: ele nunca pode ser armazenado."""
    card_holder = forms.CharField(max_length=100, label='Nome impresso no cartão')
    card_number = forms.CharField(
        max_length=23, label='Número do cartão',
        widget=forms.TextInput(attrs={'inputmode': 'numeric', 'autocomplete': 'cc-number'})
    )
    expiration_date = forms.DateField(
        label='Validade', widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
    )

    def clean_card_number(self):
        number = self.cleaned_data['card_number'].replace(' ', '').replace('-', '')
        if not number.isdigit() or not 13 <= len(number) <= 19 or not _luhn_ok(number):
            raise ValidationError("Número de cartão inválido.")
        return number

    def clean_expiration_date(self):
        date = self.cleaned_data['expiration_date']
        if date < timezone.now().date():
            raise ValidationError("Cartão vencido.")
        return date

    def save(self, model, wallet):
        return model.objects.create(
            wallet=wallet,
            card_holder=self.cleaned_data['card_holder'],
            last4=self.cleaned_data['card_number'][-4:],
            expiration_date=self.cleaned_data['expiration_date'],
        )


class RechargeForm(forms.Form):
    amount = forms.DecimalField(
        label='Valor (R$)', max_digits=8, decimal_places=2,
        min_value=Decimal('1.00'), max_value=Decimal('5000.00')
    )
