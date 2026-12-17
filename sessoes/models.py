from datetime import datetime, time

from django.db import models
from django.db.models import Q
from django.utils import timezone

from cinemas.models import Cinema, Room
from movies.models import Movie


class SessionQuerySet(models.QuerySet):
    def upcoming(self):
        """Sessões que ainda não começaram (hora guardada como 'HH:MM', então a comparação de texto funciona)."""
        now = timezone.localtime()
        return self.filter(
            Q(date__gt=now.date()) | Q(date=now.date(), hour__gt=now.strftime('%H:%M'))
        ).order_by('date', 'hour')


class Session(models.Model):
    HOURS = [
        ('13:00', '13:00'),
        ('14:00', '14:00'),
        ('16:00', '16:00'),
        ('17:00', '17:00'),
        ('19:00', '19:00'),
        ('20:00', '20:00'),
        ('22:00', '22:00'),
        ('23:00', '23:00'),
    ]

    movie=models.ForeignKey(Movie, on_delete=models.CASCADE)
    cinema=models.ForeignKey(Cinema, on_delete=models.CASCADE)
    room=models.ForeignKey(Room, on_delete=models.SET_NULL, null=True)
    date=models.DateField()
    hour=models.CharField(max_length=5, choices=HOURS)
    price=models.DecimalField(max_digits=6, decimal_places=2)

    objects = SessionQuerySet.as_manager()

    class Meta:
        unique_together = ('room', 'date', 'hour')

    def __str__(self):
        return f"{self.movie} - {self.date:%d/%m/%Y} {self.hour}"

    @property
    def starts_at(self):
        hour, minute = (int(x) for x in self.hour.split(':'))
        return timezone.make_aware(datetime.combine(self.date, time(hour, minute)))

    @property
    def has_started(self):
        return self.starts_at <= timezone.now()

    @property
    def available_seats(self):
        #calculado a partir dos tickets, assim nunca fica dessincronizado
        return self.ticket_set.filter(is_reserved=False).count()

    @property
    def has_reservations(self):
        return self.ticket_set.filter(is_reserved=True).exists()

    def generateTickets(self):
        """Cria um ticket livre por assento da sala (apaga os anteriores livres, se houver)."""
        if not self.pk:
            raise ValueError("A sessão deve ser salva antes de gerar os tickets.")
        if not self.room:
            return

        from tickets.models import Ticket
        self.ticket_set.filter(is_reserved=False).delete()
        Ticket.objects.bulk_create(
            Ticket(session=self, seatNumber=seat_number, price=self.price)
            for seat_number in range(1, self.room.seats + 1)
        )
