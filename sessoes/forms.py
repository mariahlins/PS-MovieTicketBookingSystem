from django import forms
from .models import Session
from movies.models import Movie
from cinemas.models import Cinema, Room
from django.utils import timezone
from django.core.exceptions import ValidationError
from datetime import datetime, time


class SecondStepForm(forms.ModelForm):
    date = forms.DateField(
        required=True, 
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}, format='%Y-%m-%d')
    )
    hour = forms.ChoiceField(choices=Session.HOURS, widget=forms.Select(attrs={'class': 'form-control'}))
    
    class Meta:
        model = Session
        fields = ['room', 'date', 'hour', 'price']
        labels = {'room': 'Sala', 'price': 'Preço da inteira (R$)'}
        
    def __init__(self, *args, **kwargs):
        cinema_id = kwargs.pop('cinema_id', None)
        super().__init__(*args, **kwargs)
        self.fields['room'].required = True
        self.fields['date'].label = 'Data'
        self.fields['hour'].label = 'Horário'
        if cinema_id:
            self.fields['room'].queryset = Room.objects.filter(cinema_id=cinema_id).order_by('roomNumber')

    def clean(self):
        cleaned_data = super().clean()
        room = cleaned_data.get('room')
        date = cleaned_data.get('date')
        hour = cleaned_data.get('hour')
        price = cleaned_data.get('price')

        if price is not None and price <= 0:
            self.add_error('price', "O preço deve ser maior que zero.")

        if date and hour:
            # Verificar se a data e hora são no futuro
            h, m = (int(x) for x in hour.split(':'))
            session_datetime = timezone.make_aware(datetime.combine(date, time(h, m)))
            if session_datetime <= timezone.now():
                raise ValidationError("Informações de data ou hora inválidas")

            # Verificar se já existe outra sessão com a mesma sala, data e hora
            clash = Session.objects.filter(room=room, date=date, hour=hour).exclude(pk=self.instance.pk)
            if room and clash.exists():
                raise ValidationError("Já existe uma sessão para esta sala, data e horário.")

        # Não dá para trocar a sala de uma sessão que já vendeu ingressos
        if self.instance.pk and room and room.pk != self.instance.room_id and self.instance.has_reservations:
            self.add_error('room', "Essa sessão já tem ingressos reservados; a sala não pode ser trocada.")

        return cleaned_data


class FirstStepForm(forms.Form):
    movie = forms.ModelChoiceField(queryset=Movie.objects.order_by('title'), label='Filme', widget=forms.Select(attrs={'class': 'form-control'}))
    cinema = forms.ModelChoiceField(queryset=Cinema.objects.order_by('cinemaName'), label='Cinema', widget=forms.Select(attrs={'class': 'form-control'}))
