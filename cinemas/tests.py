from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Cinema, Room


class CinemaPermissionTest(TestCase):

    def setUp(self):
        self.cliente=User.objects.create_user(username='cliente', password='x')
        self.staff=User.objects.create_user(username='staff', password='x', is_staff=True)
        self.cinema=Cinema.objects.create(cinemaName='Cine', state="AL", city="Maceió", rooms=1)
        self.room=Room.objects.create(cinema=self.cinema, roomNumber=1, seats=10)

    def test_home_publica(self):
        self.assertEqual(self.client.get(reverse('index')).status_code, 200)

    def test_home_mostra_so_filmes_com_sessao_futura(self):
        from datetime import timedelta
        from django.utils import timezone
        from movies.models import Movie
        from sessoes.models import Session
        em_cartaz=Movie.objects.create(title='Em Cartaz', plot='p', duration=90, year='2026', director='d', country='BR', rating=0)
        antigo=Movie.objects.create(title='Antigo', plot='p', duration=90, year='2020', director='d', country='BR', rating=0)
        Session.objects.create(movie=em_cartaz, cinema=self.cinema, room=self.room,
                               date=timezone.localdate() + timedelta(days=1), hour='19:00', price=10)
        Session.objects.create(movie=antigo, cinema=self.cinema, room=self.room,
                               date=timezone.localdate() - timedelta(days=3), hour='19:00', price=10)
        resp=self.client.get(reverse('index'))
        self.assertEqual(list(resp.context['now_showing']), [em_cartaz])
        self.assertEqual(len(resp.context['next_sessions']), 1)

    def test_cliente_nao_gerencia_cinemas(self):
        self.client.force_login(self.cliente)
        for url in (reverse('cinemas'), reverse('newCinema'), reverse('deleteCinema', args=[self.cinema.id])):
            self.assertRedirects(self.client.get(url), reverse('index'))
        self.client.post(reverse('deleteCinema', args=[self.cinema.id]))
        self.assertTrue(Cinema.objects.filter(pk=self.cinema.pk).exists())

    def test_staff_cria_cinema(self):
        self.client.force_login(self.staff)
        resp=self.client.post(reverse('newCinema'), {'cinemaName': 'Novo', 'state': 'AL', 'city': 'Maceió', 'rooms': 3})
        self.assertRedirects(resp, reverse('cinemas'))

    def test_editar_sala_inexistente_da_404(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('editRoom', args=[999])).status_code, 404)


class SmokeTest(TestCase):
    """Abre todas as páginas com cada tipo de usuário para pegar erros de template."""

    def test_todas_as_paginas_abrem(self):
        from datetime import timedelta
        from decimal import Decimal

        from django.utils import timezone

        from movies.models import Movie
        from sessoes.models import Session
        from tickets.models import Coupon
        from users.models import CreditCard, Review

        admin=User.objects.create_superuser(username='admin', password='x', email='a@a.com')
        cliente=User.objects.create_user(username='cliente', password='x', email='c@c.com')
        cinema=Cinema.objects.create(cinemaName='Cine', state="AL", city="Maceió", rooms=1)
        room=Room.objects.create(cinema=cinema, roomNumber=1, seats=4)
        movie=Movie.objects.create(title='F', plot='p', duration=90, year='2026', director='d', country='BR', rating=10)
        session=Session.objects.create(movie=movie, cinema=cinema, room=room,
                                       date=timezone.localdate() + timedelta(days=2), hour='20:00', price=Decimal('20'))
        session.generateTickets()
        pago, pendente, livre = list(session.ticket_set.all())[:3]
        pago.reserve(cliente.profile, 'MEIA'); pago.mark_paid()
        pendente.reserve(cliente.profile, 'NORMAL')
        pendente_cancelado=list(session.ticket_set.all())[3]
        pendente_cancelado.reserve(cliente.profile, 'IDOSO'); pendente_cancelado.cancel()
        now=timezone.now()
        coupon=Coupon.objects.create(code='C', discount=5, validFrom=now, validUntil=now + timedelta(days=1))
        CreditCard.objects.create(wallet=cliente.profile.wallet, card_holder='C', last4='1234',
                                  expiration_date=timezone.localdate() + timedelta(days=30))
        review=Review.objects.create(profile=cliente.profile, movie=movie, rate=7, comment='bom')

        public=['index', 'movies', 'sessions', 'login', 'register',
                ('movie', movie.id), ('tickets', session.id)]
        client_pages=['perfilClient', 'editProfile', 'recharge', 'walletDetail', 'addCreditCard', 'addDebitCard',
                      'activeTickets', 'ticketHistory', 'cancelledTicket',
                      ('ticketDetail', pago.id), ('ticketDetail', pendente.id), ('payTicket', pendente.id),
                      ('sessionTicket', livre.id), ('editReview', review.id), ('deleteReview', review.id)]
        admin_pages=['cinemas', 'newCinema', 'newmovie', 'coupons', 'newCoupon', 'perfilAdmin', 'perfilStaff',
                     'user', 'registerStaff', 'new_session_step1',
                     ('cinema', cinema.id), ('editCinema', cinema.id), ('newRoom', cinema.id), ('editRoom', room.id),
                     ('deleteRoom', room.id), ('deleteCinema', cinema.id), ('editMovie', movie.id),
                     ('deleteMovie', movie.id), ('editCoupon', coupon.id), ('editStaff', cliente.profile.id),
                     ('edit_session_step1', session.id), ('edit_session_step2', session.id),
                     ('deleteSession', session.id), ('tickets', session.id), 'movies', 'sessions', 'index']

        def check(pages):
            for page in pages:
                name, *args = page if isinstance(page, tuple) else (page,)
                resp=self.client.get(reverse(name, args=args))
                self.assertEqual(resp.status_code, 200, f"{name} {args} -> {resp.status_code}")

        check(public)
        self.client.force_login(cliente)
        check(client_pages)
        self.client.force_login(admin)
        check(admin_pages)
        #segundo passo da criação de sessão precisa do passo 1
        self.client.post(reverse('new_session_step1'), {'movie': movie.id, 'cinema': cinema.id})
        check(['new_session_step2'])


class SeedDemoTest(TestCase):

    def test_seed_demo_cria_dados_e_e_idempotente(self):
        from io import StringIO
        from django.core.management import call_command
        from sessoes.models import Session
        from tickets.models import Coupon

        call_command('seed_demo', days=2, stdout=StringIO())
        sessions=Session.objects.count()
        self.assertGreater(sessions, 0)
        self.assertTrue(User.objects.get(username='admin').is_superuser)
        self.assertTrue(User.objects.get(username='cliente').check_password('cinepass123'))
        self.assertTrue(Coupon.objects.filter(code='BEMVINDO10').exists())
        self.assertTrue(all(s.ticket_set.count() == s.room.seats for s in Session.objects.all()))

        call_command('seed_demo', days=2, stdout=StringIO())
        self.assertEqual(Session.objects.count(), sessions)
