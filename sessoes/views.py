from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from movies.models import Movie
from users.decorators import is_staff, staff_required

from .forms import FirstStepForm, SecondStepForm
from .models import Session


def sessions(request):
    qs=Session.objects.select_related('movie', 'cinema', 'room')
    show_past=is_staff(request.user) and request.GET.get('passadas')=='1'
    #clientes só veem sessões que ainda vão acontecer
    sessions=qs.order_by('-date', '-hour') if show_past else qs.upcoming()

    movie_id=request.GET.get('filme')
    if movie_id and movie_id.isdigit():
        sessions=sessions.filter(movie_id=movie_id)

    context={
        'sessions':sessions,
        'show_past':show_past,
        'movies':Movie.objects.order_by('title'),
        'movie_id':movie_id,
    }
    return render(request, 'sessoes/sessions.html', context)

@staff_required
def deleteSession(request, sessionId):
    session=get_object_or_404(Session, id=sessionId)

    if request.method == 'POST':
        if session.ticket_set.filter(paid=True).exists() and not session.has_started:
            messages.error(request, "Essa sessão já tem ingressos pagos. Cancele os ingressos antes de apagá-la.")
            return redirect('sessions')
        session.delete()
        messages.success(request, "Sessão apagada.")
        return redirect('sessions')

    return render(request, 'sessoes/deleteSession.html', {'session': session})

@staff_required
def newSessionStep1(request):
    form = FirstStepForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        request.session['movie_id'] = form.cleaned_data['movie'].id
        request.session['cinema_id'] = form.cleaned_data['cinema'].id
        return redirect('new_session_step2')
    return render(request, 'sessoes/newSessionStep1.html', {'form': form})

@staff_required
def newSessionStep2(request):
    movie_id = request.session.get('movie_id')
    cinema_id = request.session.get('cinema_id')
    if not movie_id or not cinema_id:
        return redirect('new_session_step1')

    form = SecondStepForm(request.POST or None, cinema_id=cinema_id)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            session = form.save(commit=False)
            session.movie_id = movie_id
            session.cinema_id = cinema_id
            session.save()
            session.generateTickets()
        request.session.pop('movie_id', None)
        request.session.pop('cinema_id', None)
        messages.success(request, "Sessão criada.")
        return redirect('sessions')

    return render(request, 'sessoes/newSessionStep2.html', {'form': form})

@staff_required
def editSession(request, sessionId):
    session=get_object_or_404(Session, id=sessionId)

    if request.method=='POST':
        form=FirstStepForm(request.POST)
        if form.is_valid():
            if session.has_reservations and (
                form.cleaned_data['movie'].id != session.movie_id or form.cleaned_data['cinema'].id != session.cinema_id
            ):
                form.add_error(None, "Essa sessão já tem ingressos reservados; filme e cinema não podem mudar.")
            else:
                #só guarda a escolha; a sessão é alterada de uma vez no passo 2
                request.session['edit_session'] = {
                    'id': session.id,
                    'movie_id': form.cleaned_data['movie'].id,
                    'cinema_id': form.cleaned_data['cinema'].id,
                }
                return redirect('edit_session_step2', sessionId=sessionId)
    else:
        form=FirstStepForm(initial={'movie':session.movie, 'cinema':session.cinema})

    return render(request, 'sessoes/editSession.html', {'form':form, 'session':session})

@staff_required
def editSessionStep2(request, sessionId):
    session=get_object_or_404(Session, id=sessionId)
    choice=request.session.get('edit_session') or {}
    if choice.get('id')!=session.id:
        choice={'movie_id': session.movie_id, 'cinema_id': session.cinema_id}

    old_room_id=session.room_id
    old_price=session.price
    form=SecondStepForm(request.POST or None, instance=session, cinema_id=choice['cinema_id'])

    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            session=form.save(commit=False)
            session.movie_id=choice['movie_id']
            session.cinema_id=choice['cinema_id']
            session.save()
            if session.room_id!=old_room_id:
                #sala nova => novos assentos (o form já garante que não havia reservas)
                session.generateTickets()
            elif session.price!=old_price:
                #o novo preço vale para os assentos ainda livres
                session.ticket_set.filter(is_reserved=False).update(price=session.price)
        request.session.pop('edit_session', None)
        messages.success(request, "Sessão atualizada.")
        return redirect('sessions')

    return render(request, 'sessoes/editSession2.html', {'form':form, 'session':session})
