from users.decorators import is_staff, staff_required
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Avg, Q

from sessoes.models import Session

from .models import Movie
from tickets.models import Ticket
from users.models import Review
from .forms import MovieForm, ReviewForm
from django.http import HttpResponseRedirect, HttpResponseNotFound
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError

#listar todos os filmes cadastrados
def movies(request):
    movies=Movie.objects.order_by('title')

    #busca por título/diretor e filtro por gênero (?q=...&genero=...)
    query=request.GET.get('q', '').strip()
    genre=request.GET.get('genero', '')
    if query:
        movies=movies.filter(Q(title__icontains=query) | Q(director__icontains=query))
    if genre and genre!='None':
        movies=movies.filter(Q(genre1=genre) | Q(genre2=genre))
    if request.GET.get('em_cartaz')=='1':
        movies=movies.filter(session__in=Session.objects.upcoming()).distinct()

    context={
        'movies':movies,
        'query':query,
        'genre':genre,
        'genres':[g for g in Movie.GENRES if g[0]!='None'],
        'only_showing':request.GET.get('em_cartaz')=='1',
    }
    return render(request, 'movies/movies.html', context)

#resgatar apenas um filmes especifico passado no request
def movie(request, movieId):
    movie=get_object_or_404(Movie, id=movieId)

    #vai filtrar todos os reviews que estão associados a esse filme para serem listados na tela
    reviews=Review.objects.filter(movie=movie).select_related('profile__user').order_by('-created_at')
    average=reviews.aggregate(avg=Avg('rate'))['avg']
    sessions=[s for s in Session.objects.upcoming().filter(movie=movie).select_related('cinema', 'room')]

    context = {'movie': movie, 'movieId': movieId, 'reviews':reviews, 'average':average, 'sessions':sessions}
    return render(request, 'movies/movie.html', context)

@staff_required
def newmovie(request):
    if request.method!='POST':
        form=MovieForm()
    else:
        #se o metodo for post, executa as seguintes linhas
        form=MovieForm(request.POST)
        #verifica se o form é valido (ex.: verifica se não tem nenhum campo em branco)
        if form.is_valid():
            try:
                #tenta salvar as informações
                form.save()
                return HttpResponseRedirect(reverse('movies'))
            except IntegrityError:
                form.add_error(None, "Erro ao salvar o formulário. Dados duplicados ou violação de integridade.")
            except Exception as e:
                    form.add_error(None, f"Erro inesperado: {e}")

    context={'form':form}
    return render(request, 'movies/newmovie.html', context)

@staff_required
def deleteMovie(request, movieId):
    try:
        #busca o filme com o Id correspondente ao passado no request
        movie=Movie.objects.get(id=movieId)
    except Movie.DoesNotExist:
        return HttpResponseNotFound("Filme não encontrado")

    if request.method == 'POST':
        #delete o filme que foi escolhido e redireciona para a página de todos os filmes
        movie.delete()
        return HttpResponseRedirect(reverse('movies'))

    context = {'movie': movie}
    return render(request, 'movies/deleteMovie.html', context)

@staff_required
def editMovie(request, movieId):
    try:
        #busca o filme passado no request pelo id
        movie=Movie.objects.get(id=movieId)
    except Movie.DoesNotExist:
        return HttpResponseNotFound("Filme não encontrado")
    
    if request.method=='POST':
        #se o metodo for post, vai recuperar as informações atuais (informações alteradas e as não alteradas)
        form=MovieForm(instance=movie, data=request.POST)
        if form.is_valid():
            try:
                #tenta salvar as informações e redireciona para a tela de filmes
                form.save()
                return HttpResponseRedirect(reverse('movies'))
            except IntegrityError:
                form.add_error(None, "Erro ao salvar. Dados duplicados ou violação de integridade")
            except Exception as e:
                    form.add_error(None, f"Erro inesperado: {e}")
    else:
        #caso contrário só completa com as informações do filme em questão
        form=MovieForm(instance=movie)

    context={'movie':movie, 'form':form}
    return render(request,'movies/editMovie.html', context)

@login_required
def newReview(request, ticketId):
    #só o dono do ticket, e apenas se ele foi pago, pode avaliar o filme
    ticket=get_object_or_404(Ticket, id=ticketId, user=request.user.profile, paid=True)

    #resgata as informações do filme e do perfil que estão associados ao ticket
    movie=ticket.session.movie
    #request.user.profile porque profile foi uma classe criada em users/models
    profile=request.user.profile

    existing=Review.objects.filter(movie=movie, profile=profile).first()
    if existing:
        messages.info(request, "Você já avaliou esse filme. Edite sua avaliação.")
        return redirect('editReview', reviewId=existing.id)

    if request.method=='POST':
        #pega as informações que o usuário digitou e completa automaticamente os campos de profile e de movie
        form=ReviewForm(request.POST, movie=movie, profile=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Avaliação publicada!")
            return redirect('movie', movieId=movie.id)
    else:
        form=ReviewForm(movie=movie, profile=profile)

    context={'form':form, 'movie': movie, 'ticket':ticket}
    return render(request,'movies/newReview.html', context)

@login_required
def editReview(request, reviewId):
    #só o autor pode editar o próprio review
    review=get_object_or_404(Review, id=reviewId, profile=request.user.profile)
    movie=review.movie

    if request.method=='POST':
        form=ReviewForm(instance=review, data=request.POST, movie=movie, profile=review.profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Avaliação atualizada.")
            return redirect('movie', movieId=movie.id)
    else:
        form=ReviewForm(instance=review, movie=movie, profile=review.profile)

    context={'review':review, 'form':form}
    return render(request,'movies/editReview.html', context)

@login_required
def deleteReview(request, reviewId):
    review=get_object_or_404(Review, id=reviewId)
    #o autor ou um funcionário (moderação) podem apagar
    if review.profile != request.user.profile and not is_staff(request.user):
        messages.error(request, "Você não pode apagar esse review.")
        return redirect('movie', movieId=review.movie.id)

    if request.method == 'POST':
        movieId=review.movie.id
        review.delete()
        messages.success(request, "Review apagado.")
        return redirect('movie', movieId=movieId)

    context = {'review': review}
    return render(request, 'movies/deleteReview.html', context)
