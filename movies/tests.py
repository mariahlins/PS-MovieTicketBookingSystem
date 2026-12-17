from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from cinemas.models import Cinema, Room
from sessoes.models import Session
from users.models import Review

from .models import Movie

MOVIE_DATA={
    'title': 'Novo Filme', 'plot': 'Enredo', 'duration': 110, 'year': '2026', 'genre1': 'Drama',
    'genre2': 'None', 'director': 'Diretora', 'country': 'BR', 'rating': 12,
}


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class MovieTest(TestCase):

    def setUp(self):
        self.staff=User.objects.create_user(username='staff', password='x', is_staff=True, email='s@s.com')
        self.cliente=User.objects.create_user(username='cliente', password='x', email='c@c.com')

    def test_cliente_nao_cadastra_filme(self):
        self.client.force_login(self.cliente)
        resp=self.client.post(reverse('newmovie'), MOVIE_DATA)
        self.assertRedirects(resp, reverse('index'))
        self.assertFalse(Movie.objects.exists())

    def test_novo_filme_notifica_usuarios(self):
        self.client.force_login(self.staff)
        with self.captureOnCommitCallbacks(execute=True):
            resp=self.client.post(reverse('newmovie'), MOVIE_DATA)
        self.assertRedirects(resp, reverse('movies'))
        self.assertEqual(len(mail.outbox), 2)

    def test_editar_filme_abre(self):
        #antes o template tinha caminho errado e dava erro 500
        movie=Movie.objects.create(**MOVIE_DATA)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('editMovie', args=[movie.id])).status_code, 200)


class ReviewTest(TestCase):

    def setUp(self):
        self.ana=User.objects.create_user(username='ana', password='x')
        self.bia=User.objects.create_user(username='bia', password='x')
        self.movie=Movie.objects.create(**MOVIE_DATA)
        cinema=Cinema.objects.create(cinemaName='Cine', state="AL", city="Maceió", rooms=1)
        room=Room.objects.create(cinema=cinema, roomNumber=1, seats=3)
        session=Session.objects.create(movie=self.movie, cinema=cinema, room=room,
                                       date=timezone.localdate() + timedelta(days=1), hour='19:00', price=Decimal('20'))
        session.generateTickets()
        self.ticket=session.ticket_set.first()
        self.ticket.reserve(self.ana.profile, 'NORMAL')

    def test_review_exige_ticket_pago(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse('newReview', args=[self.ticket.id])).status_code, 404)
        self.ticket.mark_paid()
        resp=self.client.post(reverse('newReview', args=[self.ticket.id]), {'comment': 'Ótimo', 'rate': 9})
        self.assertRedirects(resp, reverse('movie', args=[self.movie.id]))
        self.assertTrue(Review.objects.filter(profile=self.ana.profile, rate=9).exists())

    def test_nao_avalia_com_ticket_alheio(self):
        self.ticket.mark_paid()
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(reverse('newReview', args=[self.ticket.id])).status_code, 404)

    def test_nao_edita_nem_apaga_review_alheio(self):
        review=Review.objects.create(profile=self.ana.profile, movie=self.movie, rate=8, comment='ok')
        self.client.force_login(self.bia)
        resp=self.client.post(reverse('editReview', args=[review.id]), {'comment': 'hack', 'rate': 1})
        self.assertEqual(resp.status_code, 404)
        self.client.post(reverse('deleteReview', args=[review.id]))
        self.assertTrue(Review.objects.filter(pk=review.pk, comment='ok').exists())

    def test_pagina_do_filme_mostra_media(self):
        Review.objects.create(profile=self.ana.profile, movie=self.movie, rate=8, comment='ok')
        Review.objects.create(profile=self.bia.profile, movie=self.movie, rate=6, comment='ok')
        resp=self.client.get(reverse('movie', args=[self.movie.id]))
        self.assertEqual(resp.context['average'], 7)


class MovieSearchTest(TestCase):

    def setUp(self):
        self.drama=Movie.objects.create(**MOVIE_DATA)
        self.acao=Movie.objects.create(**{**MOVIE_DATA, 'title': 'Explosão', 'genre1': 'Action', 'director': 'Fulano'})
        self.misto=Movie.objects.create(**{**MOVIE_DATA, 'title': 'Misto', 'genre1': 'Comedy', 'genre2': 'Action'})

    def _titles(self, params):
        resp=self.client.get(reverse('movies'), params)
        return sorted(m.title for m in resp.context['movies'])

    def test_busca_por_titulo_e_diretor(self):
        self.assertEqual(self._titles({'q': 'explo'}), ['Explosão'])
        self.assertEqual(self._titles({'q': 'fulano'}), ['Explosão'])

    def test_filtro_por_genero_inclui_genero_secundario(self):
        self.assertEqual(self._titles({'genero': 'Action'}), ['Explosão', 'Misto'])

    def test_so_em_cartaz(self):
        cinema=Cinema.objects.create(cinemaName='Cine', state="AL", city="Maceió", rooms=1)
        room=Room.objects.create(cinema=cinema, roomNumber=1, seats=3)
        Session.objects.create(movie=self.acao, cinema=cinema, room=room,
                               date=timezone.localdate() + timedelta(days=1), hour='19:00', price=Decimal('20'))
        self.assertEqual(self._titles({'em_cartaz': '1'}), ['Explosão'])
