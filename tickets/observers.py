"""Observer: quem precisa saber que um ingresso foi pago.

`Subject` guarda os observadores e avisa todos quando um evento acontece. Hoje o único
observador é o e-mail de confirmação com QR code, mas outros (SMS, push, log) podem ser
registrados sem mexer na view de pagamento.
"""
import logging
from abc import ABC, abstractmethod
from io import BytesIO

import qrcode
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags

logger = logging.getLogger(__name__)


class Observer(ABC):
    @abstractmethod
    def update(self, ticket, event_type):
        pass


class Subject:
    def __init__(self):
        self._observers = []

    def register_observer(self, observer):
        self._observers.append(observer)

    def unregister_observer(self, observer):
        self._observers.remove(observer)

    def notify_observers(self, ticket, event_type):
        for observer in self._observers:
            #um observador com erro não impede os outros nem desfaz o pagamento
            try:
                observer.update(ticket, event_type)
            except Exception:
                logger.exception("Observer %s falhou para o ticket %s", type(observer).__name__, ticket.pk)


def ticket_qr_data(ticket):
    return (
        f"CINEPASS|ticket={ticket.id}|sessao={ticket.session_id}|assento={ticket.seatNumber}"
        f"|filme={ticket.session.movie.title}|{ticket.session.date:%d/%m/%Y} {ticket.session.hour}"
    )


def ticket_qr_png(ticket):
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
    qr.add_data(ticket_qr_data(ticket))
    qr.make(fit=True)
    buffer = BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
    return buffer.getvalue()


class TicketEmailObserver(Observer):
    def update(self, ticket, event_type):
        if event_type == 'payment_completed':
            self.send_ticket_email(ticket)

    def send_ticket_email(self, ticket):
        user = ticket.user.user
        if not user.email:
            return
        payment = ticket.payment_set.filter(kind='PURCHASE').order_by('-createdAt').first()

        context = {'user': user, 'ticket': ticket, 'payment': payment}
        html_content = render_to_string('tickets/ticketConfirmation.html', context)

        email = EmailMultiAlternatives(
            subject=f"Confirmação de Pagamento e Ticket - {ticket.session.movie.title}",
            body=strip_tags(html_content),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email],
        )
        email.attach_alternative(html_content, 'text/html')
        email.attach(f'ticket_{ticket.id}_qrcode.png', ticket_qr_png(ticket), 'image/png')
        email.send()
