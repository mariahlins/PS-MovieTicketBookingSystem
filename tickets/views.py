from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from sessoes.models import Session
from users.decorators import staff_required

from .forms import CouponForm, PaymentForm
from .models import Coupon, Ticket, TicketCancelled
from .observers import Subject, TicketEmailObserver, ticket_qr_png
from .payments import PaymentError, get_strategy
from .reservation import DefaultTicketReservation


def tickets(request, sessionId):
    Ticket.release_expired()
    session=get_object_or_404(Session.objects.select_related('movie', 'cinema', 'room'), id=sessionId)
    tickets=session.ticket_set.select_related('user__user').order_by('seatNumber')
    my_profile=getattr(request.user, 'profile', None) if request.user.is_authenticated else None
    context={
        'session': session,
        'tickets': tickets,
        'my_profile': my_profile,
        'can_buy': not session.has_started,
    }
    return render(request, 'tickets/tickets.html', context)

@login_required
def ticketHistory(request):
    Ticket.release_expired()
    profile=request.user.profile
    tickets=Ticket.objects.filter(user=profile).select_related('session__movie', 'session__cinema').order_by('-purchasedAt')
    ticketsc=TicketCancelled.objects.filter(user=profile).select_related('session__movie').order_by('-cancelledAt')
    return render(request, 'tickets/ticketHistory.html', {'tickets': tickets, 'ticketsc':ticketsc})

@login_required
def activeTickets(request):
    Ticket.release_expired()
    active_tickets=(
        #só ingressos de sessões que ainda não começaram; o resto fica no histórico
        Ticket.objects.filter(user=request.user.profile, status__in=['PENDING', 'DONE'],
                              session__in=Session.objects.upcoming())
        .select_related('session__movie', 'session__cinema')
        .order_by('session__date', 'session__hour')
    )
    return render(request, 'tickets/activeTickets.html', {'active_tickets': active_tickets})

@login_required
def cancelledTicket(request):
    ticket_cancelled=TicketCancelled.objects.filter(user=request.user.profile).select_related('session__movie').order_by('-cancelledAt')
    return render(request, 'tickets/cancelledTicket.html', {'ticket_cancelled': ticket_cancelled})


#########################
#Template Method para reserva de ticket (ver tickets/reservation.py)

@login_required
def sessionTicket(request, ticketId):
    reservation = DefaultTicketReservation(request, ticketId, request.user.profile)
    return reservation.process()


#######################
#Strategy para meios de pagamento (ver tickets/payments.py) + Observer para avisar o cliente

def _payment_context(ticket, profile, form):
    wallet=profile.wallet
    return {
        'ticket': ticket,
        'form': form,
        'wallet_balance': wallet.balance,
        'credit_cards': wallet.credit_cards.all(),
        'debit_cards': wallet.debit_cards.all(),
    }

@login_required
def payTicket(request, ticket_id):
    Ticket.release_expired()
    profile=request.user.profile
    #só o dono da reserva paga o ticket
    ticket=get_object_or_404(Ticket.objects.select_related('session__movie'), id=ticket_id, user=profile)

    if ticket.paid:
        messages.info(request, "O pagamento já foi efetuado.")
        return redirect('ticketDetail', ticket.id)
    if ticket.status!='PENDING':
        messages.error(request, "Essa reserva expirou. Escolha o assento novamente.")
        return redirect('tickets', ticket.session.id)

    form=PaymentForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        try:
            strategy=get_strategy(form.cleaned_data['payment_method'])
            with transaction.atomic():
                locked=Ticket.objects.select_for_update().select_related('session').get(id=ticket.id)
                if locked.paid or locked.status!='PENDING' or locked.user_id!=profile.id or locked.is_expired:
                    raise PaymentError("Essa reserva não está mais disponível para pagamento.")
                strategy.pay(locked, profile, form.cleaned_data)

                #observer: avisa os interessados só depois que o pagamento foi gravado
                subject=Subject()
                subject.register_observer(TicketEmailObserver())
                transaction.on_commit(lambda: subject.notify_observers(locked, 'payment_completed'))

            messages.success(request, "Pagamento concluído! Enviamos o ingresso para o seu e-mail.")
            return redirect('ticketDetail', ticket.id)
        except PaymentError as e:
            form.add_error(None, str(e))

    return render(request, 'tickets/payTicket.html', _payment_context(ticket, profile, form))


@login_required
def ticketDetail(request, ticket_id):
    """Ingresso digital: mostra o QR code para apresentar na entrada."""
    ticket=get_object_or_404(
        Ticket.objects.select_related('session__movie', 'session__cinema', 'session__room'),
        id=ticket_id, user=request.user.profile,
    )
    return render(request, 'tickets/ticketDetail.html', {'ticket': ticket})


@login_required
def ticketQrCode(request, ticket_id):
    ticket=get_object_or_404(Ticket, id=ticket_id, user=request.user.profile, paid=True)
    return HttpResponse(ticket_qr_png(ticket), content_type='image/png')

####################

@login_required
@require_POST
def cancelTicket(request, ticket_id):
    ticket=get_object_or_404(Ticket.objects.select_related('session'), id=ticket_id, user=request.user.profile)
    try:
        refunded=ticket.cancel()
        if refunded:
            messages.success(request, f'Ticket cancelado. R$ {refunded} voltaram para a sua carteira.')
        else:
            messages.success(request, 'Reserva cancelada.')
    except ValueError as e:
        messages.error(request, str(e))

    return redirect('ticketHistory')

@staff_required
def coupons(request):
    coupons=Coupon.objects.order_by('-validUntil')
    return render(request,'tickets/coupons.html', {'coupons':coupons})

@staff_required
def newCoupon(request):
    form=CouponForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        form.save()
        messages.success(request, "Cupom criado.")
        return redirect('coupons')
    return render(request, 'tickets/newCoupon.html', {'form':form})

@staff_required
def editCoupon(request, coupon_id):
    coupon=get_object_or_404(Coupon, id=coupon_id)
    form=CouponForm(request.POST or None, instance=coupon)
    if request.method=='POST' and form.is_valid():
        form.save()
        messages.success(request, "Cupom atualizado.")
        return redirect('coupons')
    return render(request, 'tickets/editCoupon.html', {'coupon':coupon, 'form':form})
