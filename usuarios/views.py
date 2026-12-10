from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.core.exceptions import ValidationError
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import PasswordResetConfirmView
from django.core.paginator import Paginator
from django.utils.http import (
    urlsafe_base64_encode,
    url_has_allowed_host_and_scheme,
)
from django.utils.encoding import force_bytes

import re
from urllib.parse import urlencode

from .models import (
    Usuario,
    HistorialAccion,
    Notificacion,
    RolUsuario,
)

from .forms import (
    RegistroForm,
    CustomLoginForm,
    CrearUsuarioAdminForm,
    EditarUsuarioForm,
    EditarPerfilForm,
    RecuperarPasswordForm,
    MAX_PASSWORD,
)

from core.utils import enviar_correo_recuperacion
from core.validators import validar_password_fuerte

from reservas.models import Reserva
from venta.models import Venta
from core.permisos import solo_admin

def terminos(request):
    return render(request, 'usuarios/terminos.html')


# ==========================================================
# INICIO
# ==========================================================

def inicio(request):

    context = {
        'titulo': 'Inicio',
        'usuario': request.user,
    }

    return render(
    request,
    'index.html',
    context
)


# ==========================================================
# LOGIN
# ==========================================================

def login_view(request):

    next_url = (
        request.GET.get('next')
        or request.POST.get('next')
        or ''
    )

    if request.user.is_authenticated:
        return redirect('inicio')

    if request.method == 'POST':

        form = CustomLoginForm(
            request,
            data=request.POST
        )

        if form.is_valid():

            user = form.get_user()

            login(request, user)

            messages.success(
                request,
                f"¡Bienvenido de nuevo, {user.primer_nombre}!"
            )

            if next_url:
                return redirect(next_url)

            return redirect('inicio')

        messages.error(
            request,
            "❌ Correo o contraseña incorrectos. "
            "Por favor, verifica los datos."
        )

    else:

        form = CustomLoginForm()

    context = {
        'form': form,
        'text': next_url,
        'titulo': 'Iniciar Sesión',
    }

    return render(
        request,
        'registration/login.html',
        context
    )


# ==========================================================
# REGISTRO
# ==========================================================

def registro_view(request):

    next_url = (
        request.GET.get('next')
        or request.POST.get('next')
        or ''
    )

    if request.method == 'POST':

        form = RegistroForm(request.POST)

        if form.is_valid():

            user = form.save(commit=False)

            # Todos los usuarios que se registran
            # desde el formulario son clientes.
            user.rol = RolUsuario.CLIENTE
            user.estado = True

            user.save()

            # Registrar la acción
            HistorialAccion.objects.create(
                usuario=user,
                tipo='usuario',
                descripcion='Creó su cuenta'
            )

            login(request, user)

            messages.success(
                request,
                "✅ ¡Usuario registrado con éxito! "
                "Tu sesión ha sido iniciada."
            )

            if next_url:
                return redirect(next_url)

            return redirect('inicio')

    else:

        form = RegistroForm()

    context = {
        'form': form,
        'next': next_url,
        'titulo': 'Registro',
    }

    return render(
        request,
        'usuarios/registro.html',
        context
    )


# ==========================================================
# LISTA DE USUARIOS
# ==========================================================

@login_required
@solo_admin
def lista_usuarios(request):

    rol_filtro = request.GET.get('rol')

    if rol_filtro:

        usuarios = Usuario.objects.filter(
            rol=rol_filtro
        )

    else:

        usuarios = Usuario.objects.all()

    usuarios = usuarios.order_by(
        'primer_nombre',
        'primer_apellido'
    )

    context = {

        'usuarios': usuarios,

        'titulo': (
            rol_filtro.capitalize()
            if rol_filtro
            else 'Todos los Usuarios'
        ),

        'total_usuarios': Usuario.objects.count(),

        'total_clientes': Usuario.objects.filter(
            rol=RolUsuario.CLIENTE
        ).count(),

        'total_barberos': Usuario.objects.filter(
            rol=RolUsuario.BARBERO
        ).count(),

        'total_admins': Usuario.objects.filter(
            rol=RolUsuario.ADMIN
        ).count(),

        'rol_filtro': rol_filtro,
    }

    return render(
        request,
        'usuarios/lista_usuarios.html',
        context
    )


# ==========================================================
# CREAR USUARIO DESDE ADMIN
# ==========================================================

@login_required
def crear_usuario_admin(request):

    if request.user.rol != RolUsuario.ADMIN:

        messages.error(
            request,
            "❌ Acceso denegado. "
            "Solo un administrador puede crear usuarios."
        )

        return redirect('lista_usuarios')

    if request.method == 'POST':

        # CORREGIDO: se pasa request.FILES para recibir la foto de perfil.
        # El <form> del HTML debe tener enctype="multipart/form-data".
        form = CrearUsuarioAdminForm(
            request.POST,
            request.FILES
        )

        if form.is_valid():

            user = form.save(commit=False)

            user.rol = form.cleaned_data['rol']

            user.estado = form.cleaned_data.get(
                'estado',
                True
            )

            user.save()

            HistorialAccion.objects.create(
                usuario=request.user,
                tipo='usuario',
                descripcion=(
                    f'Creó el usuario '
                    f'"{user.get_full_name()}" '
                    f'con rol '
                    f'{user.get_rol_display()}'
                )
            )

            messages.success(
                request,
                "✅ Usuario creado con éxito."
            )

            return redirect('lista_usuarios')

    else:

        form = CrearUsuarioAdminForm()

    context = {
        'form': form,
        'titulo': 'Crear Usuario',
    }

    return render(
        request,
        'usuarios/crear_usuario.html',
        context
    )


# ==========================================================
# CAMBIAR TEMA
# ==========================================================
@login_required
def cambiar_tema(request):

    if request.user.tema == 'dark':
        request.user.tema = 'light'
    else:
        request.user.tema = 'dark'

    request.user.save(update_fields=['tema'])

    return redirect(
        request.META.get(
            'HTTP_REFERER',
            'inicio'
        )
    )

# ==========================================================
# EDITAR USUARIO
# ==========================================================

@login_required
def editar_usuario(request, pk):

    if request.user.rol != RolUsuario.ADMIN:

        messages.error(
            request,
            "❌ Acceso denegado. "
            "Solo un administrador puede editar usuarios."
        )

        return redirect('lista_usuarios')

    usuario = get_object_or_404(
        Usuario,
        pk=pk
    )

    if request.method == 'POST':

        form = EditarUsuarioForm(
            request.POST,
            request.FILES,
            instance=usuario
        )

        if form.is_valid():

            form.save()

            HistorialAccion.objects.create(
                usuario=request.user,
                tipo='usuario',
                descripcion=(
                    f'Editó el usuario '
                    f'"{usuario.get_full_name()}"'
                )
            )

            messages.success(
                request,
                f"✅ Usuario "
                f"{usuario.get_full_name()} "
                f"actualizado con éxito."
            )

            return redirect('lista_usuarios')

    else:

        form = EditarUsuarioForm(
            instance=usuario
        )

    context = {
        'form': form,
        'usuario': usuario,
        'titulo': 'Editar Usuario',
    }

    return render(
        request,
        'usuarios/editar_usuario.html',
        context
    )


# ==========================================================
# ELIMINAR USUARIO
# ==========================================================

@login_required
def eliminar_usuario(request, pk):

    # CORREGIDO: solo un administrador puede eliminar usuarios.
    if request.user.rol != RolUsuario.ADMIN:

        messages.error(
            request,
            "❌ Acceso denegado. "
            "Solo un administrador puede eliminar usuarios."
        )

        return redirect('lista_usuarios')

    usuario = get_object_or_404(Usuario, pk=pk)

    if request.method == 'POST':
        if usuario == request.user:
            messages.error(request, "No puedes eliminar tu propia cuenta.")
        else:
            usuario.delete()
            messages.success(request, "Usuario eliminado correctamente.")
        return redirect('lista_usuarios')

    return render(
        request,
        'usuarios/eliminar_usuario.html',
        {'usuario': usuario}
    )


# ==========================================================
# RECUPERAR CONTRASEÑA
# ==========================================================

def _next_seguro(request):
    """Devuelve la URL 'next' solo si apunta a este mismo sitio."""
    next_url = request.POST.get('next') or request.GET.get('next') or ''
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return ''


def recuperar_password_view(request):

    next_url = _next_seguro(request)

    contexto_base = {
        'titulo': 'Recuperar Contraseña',
        'next': next_url,
    }

    if request.method == 'POST':

        form = RecuperarPasswordForm(
            request.POST
        )

        if form.is_valid():

            email = form.cleaned_data['email']

            try:

                usuario = Usuario.objects.get(
                    email__iexact=email
                )

            except Usuario.DoesNotExist:

                messages.error(
                    request,
                    "❌ No existe una cuenta registrada "
                    "con ese correo."
                )

                return render(
                    request,
                    'registration/recuperar.html',
                    {**contexto_base, 'form': form}
                )

            uid = urlsafe_base64_encode(
                force_bytes(usuario.pk)
            )

            token = default_token_generator.make_token(
                usuario
            )

            reset_url = request.build_absolute_uri(
                f'/recuperar/{uid}/{token}/'
            )

            # El enlace del correo recuerda a dónde volver
            if next_url:
                reset_url += '?' + urlencode({'next': next_url})

            try:

                enviar_correo_recuperacion(
                    correo_cliente=usuario.email,
                    nombre=usuario.primer_nombre,
                    reset_url=reset_url
                )

            except Exception:

                messages.error(
                    request,
                    "❌ No se pudo enviar el correo "
                    "de recuperación. "
                    "Intenta nuevamente."
                )

                return render(
                    request,
                    'registration/recuperar.html',
                    {**contexto_base, 'form': form}
                )

            return redirect(
                'password_reset_done'
            )

    else:

        form = RecuperarPasswordForm()

    return render(
        request,
        'registration/recuperar.html',
        {**contexto_base, 'form': form}
    )


class RestablecerPasswordView(PasswordResetConfirmView):
    """
    Igual que PasswordResetConfirmView, pero:
    - Inicia sesión automáticamente al cambiar la contraseña
      (Django la cierra por defecto al cambiarla).
    - Vuelve a la página indicada en ?next= (por ejemplo, el perfil).
    """

    post_reset_login = True
    post_reset_login_backend = 'django.contrib.auth.backends.ModelBackend'

    def dispatch(self, request, *args, **kwargs):
        # Django redirige al quitar el token y pierde el ?next=,
        # por eso se guarda en la sesión.
        next_url = request.GET.get('next', '')
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            request.session['reset_next'] = next_url
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        self.next_url = self.request.session.get('reset_next', '')
        response = super().form_valid(form)
        self.request.session.pop('reset_next', None)
        return response

    def get_success_url(self):
        return getattr(self, 'next_url', '') or super().get_success_url()


# ==========================================================
# PERFIL
# ==========================================================

@login_required
def perfil(request):

    form = EditarPerfilForm(
        instance=request.user
    )
    abrir_offcanvas = None
    errores_password = {
        'password_actual': [],
        'password_nueva': [],
        'password_confirmar': [],
        'general': [],
    }

    # ------------------------------------------------------
    # EDITAR PERFIL
    # ------------------------------------------------------

    if request.method == 'POST':

        if 'editar_perfil' in request.POST:

            form = EditarPerfilForm(
                request.POST,
                request.FILES,
                instance=request.user
            )

            if form.is_valid():

                form.save()

                HistorialAccion.objects.create(
                    usuario=request.user,
                    tipo='usuario',
                    descripcion='Actualizó su perfil'
                )

                messages.success(
                    request,
                    "✅ Perfil actualizado con éxito."
                )

                return redirect('perfil')

            else:
                abrir_offcanvas = 'offcanvasEditar'

        # --------------------------------------------------
        # CAMBIAR CONTRASEÑA
        # --------------------------------------------------

        elif 'cambiar_password' in request.POST:

            actual = request.POST.get(
                'password_actual',
                ''
            )

            nueva = request.POST.get(
                'password_nueva',
                ''
            )

            confirmar = request.POST.get(
                'password_confirmar',
                ''
            )

            if not actual:
                errores_password['password_actual'].append(
                    'Ingrese su contraseña actual.'
                )
            elif not request.user.check_password(actual):
                errores_password['password_actual'].append(
                    'La contraseña actual es incorrecta.'
                )

            if not nueva:
                errores_password['password_nueva'].append(
                    'Ingrese una contraseña nueva.'
                )
            elif len(nueva) > MAX_PASSWORD:
                # CORREGIDO: límite de longitud también aquí.
                errores_password['password_nueva'].append(
                    f'La contraseña no puede superar '
                    f'{MAX_PASSWORD} caracteres.'
                )
            else:
                try:
                    validar_password_fuerte(nueva)
                except ValidationError as error:
                    errores_password['password_nueva'].extend(error.messages)

            if not confirmar:
                errores_password['password_confirmar'].append(
                    'Confirme la contraseña nueva.'
                )
            elif nueva and nueva != confirmar:
                errores_password['password_confirmar'].append(
                    'Las contraseñas nuevas no coinciden.'
                )

            if not any(errores_password.values()):
                request.user.set_password(nueva)
                request.user.save()

                update_session_auth_hash(
                    request,
                    request.user
                )

                HistorialAccion.objects.create(
                    usuario=request.user,
                    tipo='sesion',
                    descripcion='Cambió su contraseña'
                )

                messages.success(
                    request,
                    "✅ Contraseña actualizada."
                )

                return redirect('perfil')

            abrir_offcanvas = 'offcanvasPassword'

    actividades = HistorialAccion.objects.all().order_by(
        '-fecha'
    )[:20]

    # ======================================================
    # RESERVAS DEL USUARIO
    # ======================================================

    reservas = Reserva.objects.filter(
        usuario=request.user
    ).order_by(
        '-fecha_reserva'
    )

    # ======================================================
    # VENTAS DEL USUARIO
    # ======================================================

    ventas = Venta.objects.filter(
        correo=request.user.email
    ).order_by(
        '-fecha'
    )

    # ======================================================
    # CONTEXTO
    # ======================================================

    context = {

        'form': form,

        'reservas': reservas,

        'ventas': ventas,

        # Historial de acciones
        'actividades': actividades,

        'abrir_offcanvas': abrir_offcanvas,

        'errores_password': errores_password,

    }

    return render(
        request,
        'private/perfil.html',
        context
    )


# ==========================================================
# MARCAR NOTIFICACIONES COMO LEÍDAS
# ==========================================================

@login_required
def marcar_notificaciones_leidas(request):

    Notificacion.objects.filter(
        usuario=request.user,
        leida=False
    ).update(
        leida=True
    )

    return redirect(
        request.META.get(
            'HTTP_REFERER',
            'inicio'
        )
    )


# ==========================================================
# DETALLE DE NOTIFICACIÓN
# ==========================================================

@login_required
def historial_notificaciones(request):
    historial = Notificacion.objects.filter(
        usuario=request.user,
        leida=True,
    ).order_by('-fecha')
    pagina = Paginator(historial, 20).get_page(request.GET.get('page'))

    return render(request, 'private/historial_notificaciones.html', {
        'pagina': pagina,
        'titulo': 'Historial de notificaciones',
        'plantilla_base': (
            'base-admin.html'
            if request.user.rol in (RolUsuario.ADMIN, RolUsuario.BARBERO)
            else 'base-clientes.html'
        ),
    })


@login_required
def detalle_notificacion(request, pk):
    notificacion = get_object_or_404(
        Notificacion.objects.select_related(
            'venta',
            'reserva__servicio',
            'producto',
            'servicio',
            'usuario_afectado',
        ),
        pk=pk,
        usuario=request.user
    )

    if not notificacion.leida:
        notificacion.leida = True
        notificacion.save(update_fields=['leida'])

    relaciones = {
        'venta': notificacion.venta,
        'reserva': notificacion.reserva,
        'producto': notificacion.producto,
        'servicio': notificacion.servicio,
        'usuario': notificacion.usuario_afectado,
    }
    objeto_relacionado = relaciones.get(notificacion.tipo)

    es_personal = request.user.rol == RolUsuario.CLIENTE
    if es_personal and notificacion.tipo == 'venta' and objeto_relacionado:
        if objeto_relacionado.codigo_usuario_id != request.user.pk:
            objeto_relacionado = None
    elif es_personal and notificacion.tipo == 'reserva' and objeto_relacionado:
        if objeto_relacionado.usuario_id != request.user.pk:
            objeto_relacionado = None

    # Las notificaciones antiguas de clientes pueden no tener la FK asociada.
    if objeto_relacionado is None and notificacion.tipo in ('venta', 'reserva'):
        match = re.search(r'#(\d+)', notificacion.mensaje)
        if match:
            filtros = {'pk': match.group(1)}
            if notificacion.tipo == 'venta':
                if es_personal:
                    filtros['codigo_usuario'] = request.user
                objeto_relacionado = Venta.objects.filter(**filtros).first()
            else:
                if es_personal:
                    filtros['usuario'] = request.user
                objeto_relacionado = Reserva.objects.filter(**filtros).first()

    context = {
        'notificacion': notificacion,
        'objeto_relacionado': objeto_relacionado,
        'titulo': 'Detalle de Notificación',
        'plantilla_base': (
            'base-admin.html'
            if request.user.rol in (RolUsuario.ADMIN, RolUsuario.BARBERO)
            else 'base-clientes.html'
        ),
    }

    return render(request, 'private/detalle_notificacion.html', context)

def terminos(request):
    return render(request, "usuarios/terminos.html")