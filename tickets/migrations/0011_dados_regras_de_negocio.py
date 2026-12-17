from django.db import migrations


def forwards(apps, schema_editor):
    Payment = apps.get_model('tickets', 'Payment')
    Ticket = apps.get_model('tickets', 'Ticket')

    #pagamentos antigos: dono vem do ticket; sem ticket eram recargas
    for payment in Payment.objects.filter(profile__isnull=True):
        if payment.ticket_id and payment.ticket.user_id:
            payment.profile_id = payment.ticket.user_id
        elif not payment.ticket_id:
            payment.kind = 'RECHARGE'
        payment.save(update_fields=['profile', 'kind'])

    #assentos livres não têm data de reserva
    Ticket.objects.filter(is_reserved=False).update(purchasedAt=None)


class Migration(migrations.Migration):

    dependencies = [
        ('tickets', '0010_regras_de_negocio'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
