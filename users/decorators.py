from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def _role_required(check, message):
    """Exige login e que o usuário passe em `check`; senão volta para a home."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if not check(request.user):
                messages.error(request, message)
                return redirect('index')
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


def is_staff(user):
    return user.is_staff or user.is_superuser


#só funcionários (staff) e administradores
staff_required = _role_required(is_staff, 'Acesso restrito a funcionários.')

#só administradores
superuser_required = _role_required(lambda u: u.is_superuser, 'Acesso restrito a administradores.')
