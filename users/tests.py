from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import CreditCard, Profile, Wallet


class ProfileModelTest(TestCase):

    def setUp(self):
        #o perfil é criado automaticamente pelo signal
        self.user=User.objects.create_user(username='testuser', password='12345')
        self.profile=self.user.profile

    def test_perfil_e_carteira_automaticos(self):
        self.assertIsInstance(self.profile, Profile)
        self.assertEqual(self.profile.wallet.balance, Decimal('0.00'))

    def test_superuser_tambem_ganha_perfil(self):
        admin=User.objects.create_superuser(username='admin', password='x', email='a@a.com')
        self.assertTrue(Wallet.objects.filter(profile__user=admin).exists())

    def testBirthDate(self):
        #a data de nascimento há de ser anterior à atual
        self.profile.birth_date=timezone.now().date() + timezone.timedelta(days=1)
        with self.assertRaises(ValidationError):
            self.profile.clean()

    def testProfileRepresentation(self):
        self.assertEqual(str(self.profile), f'{self.user.first_name} {self.user.username}: {self.user.email}')

    def testProfileDefaultReceiveNotifications(self):
        self.assertTrue(self.profile.receive_movie_notifications)


class WalletModelTest(TestCase):

    def setUp(self):
        self.user=User.objects.create_user(username='testuser', password='12345')
        self.wallet=self.user.profile.wallet
        self.wallet.balance=Decimal('100.00')
        self.wallet.save()

    def testAddBalance(self):
        self.wallet.add_balance(Decimal('50.00'))
        self.assertEqual(self.wallet.balance, Decimal('150.00'))

    def testDeductBalance(self):
        self.wallet.deduct_balance(Decimal('50.00'))
        self.assertEqual(self.wallet.balance, Decimal('50.00'))

    def testDeductBalanceInsufficient(self):
        with self.assertRaises(ValueError):
            self.wallet.deduct_balance(Decimal('200.00'))

    def testAddBalanceNegative(self):
        with self.assertRaises(ValueError):
            self.wallet.add_balance(Decimal('-50.00'))

    def testDeductBalanceNegative(self):
        with self.assertRaises(ValueError):
            self.wallet.deduct_balance(Decimal('-50.00'))


class RegisterAndProfileViewTest(TestCase):

    def test_cadastro_cria_usuario_logado_com_carteira(self):
        resp=self.client.post(reverse('register'), {
            'first_name': 'Ana', 'last_name': 'Silva', 'username': 'ana',
            'password': 'Cinema#2026', 'email': 'ana@example.com', 'birth_date': '2000-01-01',
        })
        self.assertRedirects(resp, reverse('index'))
        user=User.objects.get(username='ana')
        self.assertEqual(str(user.profile.birth_date), '2000-01-01')
        self.assertTrue(Wallet.objects.filter(profile=user.profile).exists())
        self.assertEqual(int(self.client.session['_auth_user_id']), user.id)

    def test_cadastro_rejeita_senha_fraca(self):
        resp=self.client.post(reverse('register'), {
            'first_name': 'Ana', 'last_name': 'Silva', 'username': 'ana',
            'password': '123', 'email': 'ana@example.com',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.filter(username='ana').exists())

    def test_editar_perfil_nao_mexe_na_senha(self):
        user=User.objects.create_user(username='ana', password='Cinema#2026', email='ana@example.com')
        self.client.force_login(user)
        resp=self.client.post(reverse('editProfile'), {
            'first_name': 'Ana Maria', 'last_name': 'Silva', 'email': 'ana@example.com',
            'birth_date': '1999-05-05',
        })
        self.assertRedirects(resp, reverse('perfilClient'))
        user.refresh_from_db()
        self.assertEqual(user.first_name, 'Ana Maria')
        self.assertTrue(user.check_password('Cinema#2026'))
        self.assertEqual(str(user.profile.birth_date), '1999-05-05')
        self.assertFalse(user.profile.receive_movie_notifications)

    def test_logout_exige_post(self):
        user=User.objects.create_user(username='ana', password='x')
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.assertRedirects(self.client.post(reverse('logout')), reverse('index'))


class CardTest(TestCase):

    def setUp(self):
        self.user=User.objects.create_user(username='ana', password='x')
        self.client.force_login(self.user)
        self.valid_until=(timezone.localdate() + timezone.timedelta(days=400)).isoformat()

    def test_cartao_guarda_so_ultimos_digitos(self):
        resp=self.client.post(reverse('addCreditCard'), {
            'card_holder': 'ANA SILVA', 'card_number': '4111 1111 1111 1111', 'expiration_date': self.valid_until,
        })
        self.assertRedirects(resp, reverse('walletDetail'))
        card=CreditCard.objects.get()
        self.assertEqual(card.last4, '1111')
        self.assertFalse(hasattr(card, 'cvv'))
        self.assertFalse(hasattr(card, 'card_number'))

    def test_numero_invalido_rejeitado(self):
        resp=self.client.post(reverse('addCreditCard'), {
            'card_holder': 'ANA', 'card_number': '4111111111111112', 'expiration_date': self.valid_until,
        })
        self.assertContains(resp, 'Número de cartão inválido')

    def test_nao_remove_cartao_de_outro(self):
        outro=User.objects.create_user(username='outro', password='x')
        card=CreditCard.objects.create(wallet=outro.profile.wallet, card_holder='O', last4='0000',
                                       expiration_date=timezone.localdate())
        resp=self.client.post(reverse('removeCard', args=['credito', card.id]))
        self.assertEqual(resp.status_code, 404)

    def test_recarga(self):
        resp=self.client.post(reverse('recharge'), {'amount': '50.00'})
        self.assertRedirects(resp, reverse('walletDetail'))
        self.user.profile.wallet.refresh_from_db()
        self.assertEqual(self.user.profile.wallet.balance, Decimal('50.00'))

    def test_recarga_invalida(self):
        resp=self.client.post(reverse('recharge'), {'amount': 'abc'})
        self.assertEqual(resp.status_code, 200)


class AdminPermissionTest(TestCase):

    def setUp(self):
        self.cliente=User.objects.create_user(username='cliente', password='x')
        self.staff=User.objects.create_user(username='staff', password='x', is_staff=True)
        self.admin=User.objects.create_superuser(username='admin', password='x', email='a@a.com')

    def test_cliente_nao_vira_admin(self):
        #antes qualquer usuário logado conseguia se promover a superuser
        self.client.force_login(self.cliente)
        url=reverse('editStaff', args=[self.cliente.profile.id])
        resp=self.client.post(url, {'first_name': 'x', 'last_name': 'y', 'username': 'cliente',
                                    'email': 'c@c.com', 'is_superuser': 'on', 'is_staff': 'on'})
        self.assertRedirects(resp, reverse('index'))
        self.cliente.refresh_from_db()
        self.assertFalse(self.cliente.is_superuser)

    def test_staff_nao_acessa_area_de_admin(self):
        self.client.force_login(self.staff)
        for name in ('perfilAdmin', 'user', 'registerStaff'):
            self.assertRedirects(self.client.get(reverse(name)), reverse('index'))

    def test_admin_promove_staff_sem_trocar_senha(self):
        self.client.force_login(self.admin)
        url=reverse('editStaff', args=[self.cliente.profile.id])
        resp=self.client.post(url, {'first_name': 'C', 'last_name': 'L', 'username': 'cliente',
                                    'email': 'c@c.com', 'is_staff': 'on'})
        self.assertRedirects(resp, reverse('user'))
        self.cliente.refresh_from_db()
        self.assertTrue(self.cliente.is_staff)
        self.assertTrue(self.cliente.check_password('x'))

    def test_admin_cria_funcionario(self):
        self.client.force_login(self.admin)
        resp=self.client.post(reverse('registerStaff'), {
            'first_name': 'F', 'last_name': 'G', 'username': 'func', 'password': 'Cinema#2026',
            'email': 'f@f.com', 'is_staff': 'on',
        })
        self.assertRedirects(resp, reverse('user'))
        func=User.objects.get(username='func')
        self.assertTrue(func.is_staff)
        self.assertFalse(func.is_superuser)

    def test_anonimo_vai_para_login(self):
        resp=self.client.get(reverse('perfilAdmin'))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse('login'), resp['Location'])
