import logging

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


def notifyNewMovie(movie):
    """Avisa por e-mail os usuários que querem receber novidades.

    Usa uma única conexão SMTP para todos os e-mails e nunca deixa um erro de e-mail
    quebrar o cadastro do filme."""
    from users.models import Profile

    profiles = (
        Profile.objects.filter(receive_movie_notifications=True, user__is_active=True)
        .exclude(user__email='')
        .select_related('user')
    )

    messages = []
    for profile in profiles:
        context = {'user': profile, 'movie': movie}
        email = EmailMessage(
            subject=f"Novo filme disponível: {movie.title}",
            body=render_to_string('movies/newMovieNotify.html', context),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[profile.user.email],
        )
        #define que o corpo do email vai ser enviado como html
        email.content_subtype = 'html'
        messages.append(email)

    if not messages:
        return
    try:
        get_connection().send_messages(messages)
    except Exception:
        logger.exception("Falha ao enviar notificação do filme %s", movie.pk)
