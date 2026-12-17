from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from cinemas.models import Cinema, Room
from movies.models import Movie

from .models import Session


class SessionTest(TestCase):

    def setUp(self):
        self.staff=User.objects.create_user(username='staff', password='x', is_staff=True)
        self.cliente=User.objects.create_user(username='cliente', password='x')
        self.movie=Movie.objects.create(title="Filme", plot="...", duration=100, year='2026',
                                        director='X', country='BR', rating=10)
        self.cinema=Cinema.objects.create(cinemaName='Cine', state="AL", city="Maceió", rooms=2)
        self.room1=Room.objects.create(cinema=self.cinema, roomNumber=1, seats=5)
        self.room2=Room.objects.create(cinema=self.cinema, roomNumber=2, seats=8)
        self.tomorrow=timezone.localdate() + timedelta(days=1)
        self.session=Session.objects.create(movie=self.movie, cinema=self.cinema, room=self.room1,
                                            date=self.tomorrow, hour='19:00', price=Decimal('20'))
        self.session.generateTickets()
        self.past=Session.objects.create(movie=self.movie, cinema=self.cinema, room=self.room1,
                                         date=timezone.localdate() - timedelta(days=1), hour='19:00', price=Decimal('20'))

    def _edit(self, **data):
        self.client.force_login(self.staff)
        self.client.post(reverse('edit_session_step1', args=[self.session.id]),
                         {'movie': self.movie.id, 'cinema': self.cinema.id})
        payload={'room': self.room1.id, 'date': self.tomorrow.isoformat(), 'hour': '19:00', 'price': '20.00'}
        payload.update(data)
        return self.client.post(reverse('edit_session_step2', args=[self.session.id]), payload)

    def test_cliente_so_ve_sessoes_futuras(self):
        resp=self.client.get(reverse('sessions'))
        self.assertEqual(list(resp.context['sessions']), [self.session])

    def test_staff_ve_passadas_se_pedir(self):
        self.client.force_login(self.staff)
        resp=self.client.get(reverse('sessions') + '?passadas=1')
        self.assertEqual(len(resp.context['sessions']), 2)

    def test_cliente_nao_cria_sessao(self):
        self.client.force_login(self.cliente)
        self.assertRedirects(self.client.get(reverse('new_session_step1')), reverse('index'))

    def test_criar_sessao_gera_tickets(self):
        self.client.force_login(self.staff)
        self.client.post(reverse('new_session_step1'), {'movie': self.movie.id, 'cinema': self.cinema.id})
        resp=self.client.post(reverse('new_session_step2'), {
            'room': self.room2.id, 'date': self.tomorrow.isoformat(), 'hour': '22:00', 'price': '25.00'})
        self.assertRedirects(resp, reverse('sessions'))
        nova=Session.objects.get(room=self.room2)
        self.assertEqual(nova.ticket_set.count(), 8)

    def test_editar_sem_mudar_horario_funciona(self):
        #antes a sessão "conflitava com ela mesma" e a edição falhava
        resp=self._edit(price='30.00')
        self.assertRedirects(resp, reverse('sessions'))
        self.session.refresh_from_db()
        self.assertEqual(self.session.price, Decimal('30.00'))
        self.assertEqual(set(self.session.ticket_set.values_list('price', flat=True)), {Decimal('30.00')})

    def test_trocar_sala_regenera_assentos(self):
        resp=self._edit(room=self.room2.id)
        self.assertRedirects(resp, reverse('sessions'))
        self.assertEqual(self.session.ticket_set.count(), 8)

    def test_nao_troca_sala_com_reserva(self):
        ticket=self.session.ticket_set.first()
        ticket.reserve(self.cliente.profile, 'NORMAL')
        resp=self._edit(room=self.room2.id)
        self.assertEqual(resp.status_code, 200)
        self.session.refresh_from_db()
        self.assertEqual(self.session.room, self.room1)

    def test_conflito_de_sala_e_horario(self):
        outra=Session.objects.create(movie=self.movie, cinema=self.cinema, room=self.room2,
                                     date=self.tomorrow, hour='22:00', price=Decimal('20'))
        resp=self._edit(room=self.room2.id, hour='22:00')
        self.assertContains(resp, 'Já existe uma sessão')
        self.assertTrue(Session.objects.filter(pk=outra.pk).exists())
