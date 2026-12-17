import uuid

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from tickets.models import Payment
from users.decorators import staff_required, superuser_required

from .forms import CardForm, ProfileEditForm, RechargeForm, SignUpForm, SignUpFormStaff, StaffEditForm
from .models import CreditCard, DebitCard, Profile, Wallet


@require_POST
def logoutView(request):
    logout(request)
    return redirect('index')

@login_required
def perfilClient(request):
    return render(request, 'users/perfilClient.html')

def _dashboard(request):
    from django.db.models import Sum
    from cinemas.models import Cinema
    from movies.models import Movie
    from sessoes.models import Session
    from tickets.models import Coupon, Ticket

    today=timezone.localdate()
    purchases=Payment.objects.filter(kind='PURCHASE', status='COMPLETED')
    context={
        'stats': {
            'movies': Movie.objects.count(),
            'cinemas': Cinema.objects.count(),
            'upcoming_sessions': Session.objects.upcoming().count(),
            'sold_today': purchases.filter(paidAt__date=today).count(),
            'revenue_today': purchases.filter(paidAt__date=today).aggregate(t=Sum('amount'))['t'] or 0,
            'revenue_total': purchases.aggregate(t=Sum('amount'))['t'] or 0,
            'pending': Ticket.objects.filter(status='PENDING').count(),
            'active_coupons': sum(1 for c in Coupon.objects.filter(active=True) if c.is_valid()),
        },
        'next_sessions': Session.objects.upcoming().select_related('movie', 'cinema', 'room')[:5],
    }
    return render(request, 'users/perfilStaff.html', context)

@staff_required
def perfilStaff(request):
    return _dashboard(request)

@superuser_required
def perfilAdmin(request):
    return _dashboard(request)

@superuser_required
def user(request):
    users=Profile.objects.select_related('user').order_by('user__username')
    return render(request, 'users/user.html', {'users':users})

def register(request):
    if request.user.is_authenticated:
        return redirect('index')

    if request.method=='POST':
        form=SignUpForm(data=request.POST)
        if form.is_valid():
            newUser=form.save()
            login(request, newUser, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, f"Bem-vindo(a), {newUser.first_name}!")
            return redirect('index')
    else:
        form=SignUpForm()

    return render(request, 'users/register.html', {'form':form})

@superuser_required
def registerStaff(request):
    if request.method == 'POST':
        form = SignUpFormStaff(data=request.POST)
        if form.is_valid():
            newUser=form.save()
            newUser.is_staff=form.cleaned_data['is_staff']
            newUser.is_superuser=form.cleaned_data['is_superuser']
            newUser.save(update_fields=['is_staff','is_superuser'])
            messages.success(request, f"Usuário {newUser.username} criado.")
            return redirect('user')
    else:
        form = SignUpFormStaff()

    return render(request, 'users/registerStaff.html', {'form': form})

@login_required
def editProfile(request):
    if request.method == 'POST':
        form = ProfileEditForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Perfil atualizado.")
            return redirect('perfilClient')
    else:
        form = ProfileEditForm(instance=request.user)

    return render(request, 'users/editProfile.html', {'form': form})


@superuser_required
def editStaff(request, userId):
    profile = get_object_or_404(Profile.objects.select_related('user'), id=userId)
    edited_user = profile.user

    if request.method == 'POST':
        form = StaffEditForm(request.POST, instance=edited_user)
        if form.is_valid():
            #evita que o admin remova o próprio acesso de administrador sem querer
            if edited_user == request.user and not form.cleaned_data['is_superuser']:
                form.add_error('is_superuser', "Você não pode remover seu próprio acesso de administrador.")
            else:
                form.save()
                messages.success(request, f"Usuário {edited_user.username} atualizado.")
                return redirect('user')
    else:
        form = StaffEditForm(instance=edited_user)

    return render(request, 'users/editStaff.html', {'profile': profile, 'form': form})


#wallet
@login_required
def recharge(request):
    if request.method=='POST':
        form=RechargeForm(request.POST)
        if form.is_valid():
            amount=form.cleaned_data['amount']
            with transaction.atomic():
                wallet=Wallet.objects.select_for_update().get(profile=request.user.profile)
                Payment.objects.create(
                    ticket=None, #é none pq é uma recarga e não de fato uma compra
                    profile=request.user.profile,
                    amount=amount,
                    payMethod='PIX',
                    kind='RECHARGE',
                    status='COMPLETED',
                    transactionId=str(uuid.uuid4()),
                    paidAt=timezone.now(),
                )
                wallet.add_balance(amount)
            messages.success(request, f"A quantia de R$ {amount} foi adicionada com sucesso à sua carteira via PIX!")
            return redirect('walletDetail')
    else:
        form=RechargeForm()

    return render(request, 'users/recharge.html', {'form':form})

@login_required
def walletDetail(request):
    wallet=request.user.profile.wallet
    payments=Payment.objects.filter(profile=request.user.profile).order_by('-createdAt')[:20]
    return render(request, 'users/walletDetail.html', {
        'wallet':wallet,
        'credit_cards': wallet.credit_cards.all(),
        'debit_cards': wallet.debit_cards.all(),
        'payments': payments,
    })

def _addCard(request, model, title):
    if request.method=='POST':
        form=CardForm(request.POST)
        if form.is_valid():
            form.save(model, request.user.profile.wallet)
            messages.success(request, "Cartão adicionado.")
            return redirect('walletDetail')
    else:
        form=CardForm()
    return render(request, 'users/addCard.html', {'form':form, 'title':title})

@login_required
def addCreditCard(request):
    return _addCard(request, CreditCard, 'Adicionar cartão de crédito')

@login_required
def addDebitCard(request):
    return _addCard(request, DebitCard, 'Adicionar cartão de débito')

@login_required
@require_POST
def removeCard(request, kind, cardId):
    model={'credito':CreditCard, 'debito':DebitCard}.get(kind)
    if model is None:
        return redirect('walletDetail')
    card=get_object_or_404(model, id=cardId, wallet=request.user.profile.wallet)
    card.delete()
    messages.success(request, "Cartão removido.")
    return redirect('walletDetail')
