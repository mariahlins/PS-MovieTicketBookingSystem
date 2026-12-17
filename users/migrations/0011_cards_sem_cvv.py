from django.db import migrations, models


def copy_last4(apps, schema_editor):
    for model_name in ('CreditCard', 'DebitCard'):
        Card = apps.get_model('users', model_name)
        for card in Card.objects.all():
            card.last4 = (card.card_number or '')[-4:]
            card.save(update_fields=['last4'])


def create_missing_profiles(apps, schema_editor):
    User = apps.get_model('auth', 'User')
    Profile = apps.get_model('users', 'Profile')
    Wallet = apps.get_model('users', 'Wallet')
    for user in User.objects.filter(profile__isnull=True):
        Profile.objects.create(user=user)
    for profile in Profile.objects.filter(wallet__isnull=True):
        Wallet.objects.create(profile=profile)


class Migration(migrations.Migration):

    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('users', '0010_profile_receive_movie_notifications_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='creditcard',
            name='last4',
            field=models.CharField(default='', max_length=4),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='debitcard',
            name='last4',
            field=models.CharField(default='', max_length=4),
            preserve_default=False,
        ),
        migrations.RunPython(copy_last4, migrations.RunPython.noop),
        migrations.RemoveField(model_name='creditcard', name='card_number'),
        migrations.RemoveField(model_name='creditcard', name='cvv'),
        migrations.RemoveField(model_name='debitcard', name='card_number'),
        migrations.RemoveField(model_name='debitcard', name='cvv'),
        migrations.RunPython(create_missing_profiles, migrations.RunPython.noop),
    ]
