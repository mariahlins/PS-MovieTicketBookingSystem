"""Template Method: fluxo de reserva de ingresso.

`TicketReservationTemplate.process()` define a sequência fixa de etapas
(liberar reservas vencidas -> validar formulário -> travar o assento -> conferir disponibilidade
-> escolher tipo e cupom -> reservar -> pós-reserva). As subclasses decidem como cada etapa variável
é feita (`get_ticket_type`, `get_coupon`, `reserve_ticket`, `after_reservation`).
"""
from abc import ABC, abstractmethod

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from .forms import TicketForm
from .models import Ticket


class TicketReservationTemplate(ABC):
    template_name = 'tickets/sessionTicket.html'

    def __init__(self, request, ticket_id, profile):
        self.request = request
        self.ticket_id = ticket_id
        self.profile = profile

    #método template: a ordem das etapas não muda
    def process(self):
        Ticket.release_expired()
        ticket = get_object_or_404(Ticket.objects.select_related('session__movie', 'session__cinema'), id=self.ticket_id)

        problem = self.availability_problem(ticket)
        if problem:
            messages.error(self.request, problem)
            return redirect('tickets', ticket.session.id)

        form = TicketForm(self.request.POST or None)
        if self.request.method == 'POST' and form.is_valid():
            try:
                with transaction.atomic():
                    #trava a linha do assento: duas pessoas não reservam o mesmo lugar ao mesmo tempo
                    ticket = Ticket.objects.select_for_update().select_related('session').get(id=self.ticket_id)
                    problem = self.availability_problem(ticket)
                    if problem:
                        raise ValidationError(problem)
                    ticket_type = self.get_ticket_type(form)
                    coupon = self.get_coupon(form)
                    self.reserve_ticket(ticket, ticket_type, coupon)
                return self.after_reservation(ticket)
            except ValidationError as e:
                for msg in e.messages:
                    form.add_error(None, msg)

        return render(self.request, self.template_name, {
            'ticket': ticket,
            'form': form,
            'prices': self.price_table(ticket),
        })

    # ---------- etapas fixas ----------

    def availability_problem(self, ticket):
        if ticket.is_reserved:
            return "Esse assento já foi reservado. Escolha outro."
        if ticket.session.has_started:
            return "Essa sessão já começou."
        return None

    def price_table(self, ticket):
        return [(key, label, ticket.calculate_price(key)) for key, label in Ticket.TICKET_TYPES]

    # ---------- etapas que as subclasses definem ----------

    @abstractmethod
    def get_ticket_type(self, form):
        pass

    @abstractmethod
    def get_coupon(self, form):
        pass

    @abstractmethod
    def reserve_ticket(self, ticket, ticket_type, coupon):
        pass

    def after_reservation(self, ticket):
        #gancho opcional
        return redirect('payTicket', ticket.id)


class DefaultTicketReservation(TicketReservationTemplate):
    def get_ticket_type(self, form):
        return form.cleaned_data['ticketType']

    def get_coupon(self, form):
        return form.cleaned_data.get('coupon_code')

    def reserve_ticket(self, ticket, ticket_type, coupon):
        ticket.reserve(self.profile, ticket_type, coupon)

    def after_reservation(self, ticket):
        minutes = int(Ticket.reservation_timeout().total_seconds() // 60)
        messages.success(
            self.request,
            f"Assento {ticket.seatNumber} reservado! Você tem {minutes} minutos para pagar.",
        )
        return super().after_reservation(ticket)
