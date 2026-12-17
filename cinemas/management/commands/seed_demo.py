from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from cinemas.models import Cinema, Room
from movies.models import Movie
from sessoes.models import Session
from tickets.models import Coupon

DEMO_PASSWORD = 'cinepass123'

MOVIES = [
    dict(title='A Última Estação', plot='Uma maquinista descobre que o último trem da noite leva passageiros que não deveriam existir.',
         duration=118, genre1='Mystery', genre2='Thriller', year='2026', director='Helena Prado', country='Brasil', rating=14),
    dict(title='Maré Alta', plot='Três amigos de infância tentam salvar a barraca de praia da família durante um verão caótico em Maceió.',
         duration=97, genre1='Comedy', genre2='Drama', year='2025', director='Rui Tavares', country='Brasil', rating=10),
    dict(title='Órbita Zero', plot='A tripulação de uma estação espacial precisa decidir quem volta para a Terra quando só resta uma cápsula.',
         duration=131, genre1='Sci-Fi', genre2='Adventure', year='2026', director='Kenji Arai', country='Japão', rating=12),
    dict(title='O Jardim de Papel', plot='Uma ilustradora aposentada e a neta constroem um mundo de papel que começa a ganhar vida.',
         duration=88, genre1='Animation', genre2='Fantasy', year='2025', director='Clara Mendes', country='Portugal', rating=0),
    dict(title='Sombras no Sótão', plot='Uma família se muda para uma casa antiga e percebe que os barulhos no sótão seguem um padrão.',
         duration=104, genre1='Horror', genre2='Psychological Horror', year='2026', director='Marcos Leal', country='Brasil', rating=16),
]

HOURS = ['14:00', '17:00', '19:00', '22:00']


class Command(BaseCommand):
    help = 'Cria dados de demonstração: usuários, cinemas, salas, filmes, sessões dos próximos dias e um cupom.'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=7, help='Quantos dias de sessões criar (padrão 7).')

    @transaction.atomic
    def handle(self, *args, **options):
        #filmes antes dos usuários, para não disparar e-mails de "filme novo" para as contas de demo
        movies = []
        for data in MOVIES:
            movie, _ = Movie.objects.get_or_create(title=data['title'], defaults=data)
            movies.append(movie)

        admin = self._user('admin', 'Admin', is_staff=True, is_superuser=True)
        self._user('funcionario', 'Funcionário', is_staff=True)
        cliente = self._user('cliente', 'Cliente')
        if cliente.profile.wallet.balance < Decimal('100'):
            cliente.profile.wallet.add_balance(Decimal('100.00'))

        cinemas = []
        for name, city, state in [('CinePass Centro', 'Maceió', 'AL'), ('CinePass Shopping', 'Recife', 'PE')]:
            cinema, _ = Cinema.objects.get_or_create(cinemaName=name, defaults={'city': city, 'state': state, 'rooms': 2})
            for number, seats in [(1, 40), (2, 30)]:
                Room.objects.get_or_create(cinema=cinema, roomNumber=number, defaults={'seats': seats})
            cinemas.append(cinema)

        created = 0
        today = timezone.localdate()
        slot = 0
        for day in range(options['days']):
            date = today + timedelta(days=day)
            for cinema in cinemas:
                for room in cinema.room_set.all():
                    for hour in HOURS[room.roomNumber % 2::2]:
                        movie = movies[slot % len(movies)]
                        slot += 1
                        price = Decimal('32.00') if hour >= '19:00' else Decimal('24.00')
                        session, was_created = Session.objects.get_or_create(
                            room=room, date=date, hour=hour,
                            defaults={'movie': movie, 'cinema': cinema, 'price': price},
                        )
                        if was_created:
                            session.generateTickets()
                            created += 1

        now = timezone.now()
        Coupon.objects.get_or_create(code='BEMVINDO10', defaults={
            'discount': Decimal('10'), 'active': True,
            'validFrom': now - timedelta(days=1), 'validUntil': now + timedelta(days=90),
        })

        self.stdout.write(self.style.SUCCESS(
            f'Pronto: {len(movies)} filmes, {len(cinemas)} cinemas, {created} sessões novas, cupom BEMVINDO10.'
        ))
        self.stdout.write(
            f'Logins (senha "{DEMO_PASSWORD}"): {admin.username} (administrador), funcionario (staff), cliente (R$ 100 na carteira).'
        )

    def _user(self, username, first_name, is_staff=False, is_superuser=False):
        user, created = User.objects.get_or_create(username=username, defaults={
            'first_name': first_name, 'last_name': 'Demo', 'email': f'{username}@cinepass.local',
            'is_staff': is_staff, 'is_superuser': is_superuser,
        })
        if created:
            user.set_password(DEMO_PASSWORD)
            user.save()
        return user
