from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from cinemas.models import Cinema, Room
from movies.models import Movie
from sessoes.models import Session
from users.models import CreditCard

from .models import Coupon, Payment, Ticket, TicketCancelled


class BaseTicketTest(TestCase):
    """Cria cinema, sala com 10 lugares, sessão amanhã (R$ 20) e um cliente com R$ 100 na carteira."""

    def setUp(self):
        self.user=User.objects.create_user(username='cliente', password='senha-forte-123', email='cliente@example.com')
        self.profile=self.user.profile
        self.profile.wallet.add_balance(Decimal('100.00'))

        self.movie=Movie.objects.create(title="Filme Teste", plot="...", duration=120, year='2026',
                                        director='X', country='BR', rating=14)
        self.cinema=Cinema.objects.create(cinemaName='Cine', state="AL", city="Maceió", rooms=1)
        self.room=Room.objects.create(cinema=self.cinema, roomNumber=1, seats=10)
        self.session=Session.objects.create(
            movie=self.movie, cinema=self.cinema, room=self.room,
            date=timezone.localdate() + timedelta(days=1), hour="19:00", price=Decimal('20.00'),
        )
        self.session.generateTickets()
        self.ticket=Ticket.objects.get(session=self.session, seatNumber=1)

        now=timezone.now()
        self.coupon=Coupon.objects.create(code='DESC10', discount=10, active=True,
                                          validFrom=now - timedelta(days=1), validUntil=now + timedelta(days=30))


class TicketModelTest(BaseTicketTest):

    def test_generate_tickets_cria_um_por_assento(self):
        self.assertEqual(self.session.ticket_set.count(), 10)
        self.assertEqual(self.session.available_seats, 10)

    def test_reserva_normal(self):
        self.ticket.reserve(self.profile, 'NORMAL')
        self.assertEqual(self.ticket.status, 'PENDING')
        self.assertTrue(self.ticket.is_reserved)
        self.assertEqual(self.ticket.price, Decimal('20.00'))
        self.assertEqual(self.session.available_seats, 9)

    def test_precos_por_tipo_e_cupom(self):
        self.assertEqual(self.ticket.calculate_price('MEIA'), Decimal('10.00'))
        self.assertEqual(self.ticket.calculate_price('IDOSO'), Decimal('12.00'))
        self.assertEqual(self.ticket.calculate_price('MEIA', self.coupon), Decimal('9.00'))

    def test_reservar_assento_ocupado_falha(self):
        self.ticket.reserve(self.profile, 'NORMAL')
        with self.assertRaises(ValidationError):
            self.ticket.reserve(self.profile, 'NORMAL')

    def test_apply_coupon(self):
        self.ticket.reserve(self.profile, 'NORMAL')
        self.assertEqual(self.ticket.apply_coupon('desc10'), Decimal('18.00'))

    def test_cupom_expirado(self):
        self.coupon.validUntil=timezone.now() - timedelta(minutes=1)
        self.coupon.save()
        with self.assertRaises(ValidationError):
            Coupon.get_valid('DESC10')

    def test_cancelar_libera_com_preco_cheio(self):
        #antes, o desconto ficava gravado e o próximo comprador pagava "meia da meia"
        self.ticket.reserve(self.profile, 'MEIA', self.coupon)
        self.ticket.cancel()
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, 'FREE')
        self.assertIsNone(self.ticket.user)
        self.assertIsNone(self.ticket.coupon)
        self.assertEqual(self.ticket.price, Decimal('20.00'))
        self.ticket.reserve(self.profile, 'MEIA')
        self.assertEqual(self.ticket.price, Decimal('10.00'))

    def test_cancelar_pago_reembolsa_carteira(self):
        self.ticket.reserve(self.profile, 'NORMAL')
        self.ticket.mark_paid()
        refunded=self.ticket.cancel()
        self.profile.wallet.refresh_from_db()
        self.assertEqual(refunded, Decimal('20.00'))
        self.assertEqual(self.profile.wallet.balance, Decimal('120.00'))
        self.assertTrue(TicketCancelled.objects.filter(original_ticket_id=self.ticket.id, refunded=Decimal('20.00')).exists())
        self.assertTrue(Payment.objects.filter(kind='REFUND', profile=self.profile).exists())

    def test_reserva_expirada_e_liberada(self):
        self.ticket.reserve(self.profile, 'NORMAL')
        Ticket.objects.filter(pk=self.ticket.pk).update(purchasedAt=timezone.now() - timedelta(hours=1))
        self.assertEqual(Ticket.release_expired(), 1)
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.is_reserved)

    def test_reserva_paga_nao_expira(self):
        self.ticket.reserve(self.profile, 'NORMAL')
        self.ticket.mark_paid()
        Ticket.objects.filter(pk=self.ticket.pk).update(purchasedAt=timezone.now() - timedelta(hours=1))
        self.assertEqual(Ticket.release_expired(), 0)

    def test_sessao_passada_nao_reserva(self):
        self.session.date=timezone.localdate() - timedelta(days=1)
        self.session.save()
        self.ticket.refresh_from_db()
        with self.assertRaises(ValidationError):
            self.ticket.reserve(self.profile, 'NORMAL')


class ReservationViewTest(BaseTicketTest):

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_reserva_pela_view_vai_para_pagamento(self):
        resp=self.client.post(reverse('sessionTicket', args=[self.ticket.id]),
                              {'ticketType': 'MEIA', 'coupon_code': 'DESC10'})
        self.assertRedirects(resp, reverse('payTicket', args=[self.ticket.id]))
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.user, self.profile)
        self.assertEqual(self.ticket.price, Decimal('9.00'))

    def test_cupom_invalido_mostra_erro(self):
        resp=self.client.post(reverse('sessionTicket', args=[self.ticket.id]),
                              {'ticketType': 'NORMAL', 'coupon_code': 'NAOEXISTE'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Cupom não encontrado')
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.is_reserved)

    def test_assento_ocupado_redireciona(self):
        outro=User.objects.create_user(username='outro', password='x')
        self.ticket.reserve(outro.profile, 'NORMAL')
        resp=self.client.get(reverse('sessionTicket', args=[self.ticket.id]))
        self.assertRedirects(resp, reverse('tickets', args=[self.session.id]))

    def test_mapa_de_assentos(self):
        resp=self.client.get(reverse('tickets', args=[self.session.id]))
        self.assertContains(resp, 'seat-free', count=10 + 1)  #10 assentos + legenda


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class PaymentViewTest(BaseTicketTest):

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        self.ticket.reserve(self.profile, 'NORMAL')
        self.url=reverse('payTicket', args=[self.ticket.id])

    def test_pagamento_com_carteira(self):
        with self.captureOnCommitCallbacks(execute=True):
            resp=self.client.post(self.url, {'payment_method': 'WALLET'})
        self.assertRedirects(resp, reverse('ticketDetail', args=[self.ticket.id]))
        self.ticket.refresh_from_db()
        self.profile.wallet.refresh_from_db()
        self.assertTrue(self.ticket.paid)
        self.assertEqual(self.ticket.status, 'DONE')
        self.assertEqual(self.profile.wallet.balance, Decimal('80.00'))
        payment=Payment.objects.get(ticket=self.ticket, kind='PURCHASE')
        self.assertEqual(payment.payMethod, 'WALLET')
        self.assertIsNotNone(payment.paidAt)
        #observer enviou o e-mail com o QR code
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].attachments[0][2], 'image/png')

    def test_saldo_insuficiente(self):
        wallet=self.profile.wallet
        wallet.balance=Decimal('5.00')
        wallet.save()
        resp=self.client.post(self.url, {'payment_method': 'WALLET'})
        self.assertContains(resp, 'Saldo insuficiente')
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.paid)

    def test_pagamento_com_cartao_de_credito(self):
        card=CreditCard.objects.create(wallet=self.profile.wallet, card_holder='Cliente', last4='1111',
                                       expiration_date=timezone.localdate() + timedelta(days=365))
        resp=self.client.post(self.url, {'payment_method': 'CREDIT_CARD', 'credit_card_id': card.id})
        self.assertRedirects(resp, reverse('ticketDetail', args=[self.ticket.id]))
        self.assertTrue(Payment.objects.filter(ticket=self.ticket, payMethod='CREDIT_CARD').exists())

    def test_cartao_vencido_recusado(self):
        card=CreditCard.objects.create(wallet=self.profile.wallet, card_holder='Cliente', last4='1111',
                                       expiration_date=timezone.localdate() - timedelta(days=1))
        resp=self.client.post(self.url, {'payment_method': 'CREDIT_CARD', 'credit_card_id': card.id})
        self.assertContains(resp, 'vencido')

    def test_cartao_de_outro_cliente_recusado(self):
        outro=User.objects.create_user(username='outro', password='x')
        card=CreditCard.objects.create(wallet=outro.profile.wallet, card_holder='Outro', last4='2222',
                                       expiration_date=timezone.localdate() + timedelta(days=365))
        resp=self.client.post(self.url, {'payment_method': 'CREDIT_CARD', 'credit_card_id': card.id})
        self.assertContains(resp, 'Selecione um cartão de crédito')

    def test_outro_usuario_nao_paga_ticket_alheio(self):
        outro=User.objects.create_user(username='outro', password='x')
        self.client.force_login(outro)
        resp=self.client.post(self.url, {'payment_method': 'PIX'})
        self.assertEqual(resp.status_code, 404)

    def test_reserva_expirada_nao_pode_ser_paga(self):
        Ticket.objects.filter(pk=self.ticket.pk).update(purchasedAt=timezone.now() - timedelta(hours=1))
        resp=self.client.post(self.url, {'payment_method': 'PIX'})
        self.assertEqual(resp.status_code, 404)  #liberada => não é mais do cliente

    def test_falha_no_email_nao_desfaz_pagamento(self):
        with override_settings(EMAIL_BACKEND='tickets.tests.BrokenEmailBackend'):
            with self.captureOnCommitCallbacks(execute=True):
                resp=self.client.post(self.url, {'payment_method': 'PIX'})
        self.assertRedirects(resp, reverse('ticketDetail', args=[self.ticket.id]))
        self.ticket.refresh_from_db()
        self.assertTrue(self.ticket.paid)

    def test_cancelar_pelo_post(self):
        resp=self.client.post(reverse('cancelTicket', args=[self.ticket.id]))
        self.assertRedirects(resp, reverse('ticketHistory'))
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.is_reserved)

    def test_qr_code_do_ingresso_pago(self):
        self.ticket.mark_paid()
        resp=self.client.get(reverse('ticketQrCode', args=[self.ticket.id]))
        self.assertEqual(resp['Content-Type'], 'image/png')


class BrokenEmailBackend:
    def __init__(self, *args, **kwargs):
        pass

    def send_messages(self, messages):
        raise ConnectionError("SMTP fora do ar")


class CouponPermissionTest(TestCase):

    def test_cliente_nao_acessa_cupons(self):
        user=User.objects.create_user(username='cliente', password='x')
        self.client.force_login(user)
        for name in ('coupons', 'newCoupon'):
            self.assertRedirects(self.client.get(reverse(name)), reverse('index'))

    def test_staff_cria_cupom(self):
        staff=User.objects.create_user(username='staff', password='x', is_staff=True)
        self.client.force_login(staff)
        resp=self.client.post(reverse('newCoupon'), {
            'code': 'natal', 'discount': '15', 'active': 'on',
            'validFrom': '2026-12-01T00:00', 'validUntil': '2026-12-31T23:59',
        })
        self.assertRedirects(resp, reverse('coupons'))
        self.assertTrue(Coupon.objects.filter(code='NATAL').exists())

    def test_cupom_com_datas_invertidas(self):
        staff=User.objects.create_user(username='staff', password='x', is_staff=True)
        self.client.force_login(staff)
        resp=self.client.post(reverse('newCoupon'), {
            'code': 'X', 'discount': '15', 'active': 'on',
            'validFrom': '2026-12-31T00:00', 'validUntil': '2026-12-01T00:00',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Coupon.objects.exists())
