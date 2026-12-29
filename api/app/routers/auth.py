"""Endpoints de registro, login, logout, perfil y recuperación de contraseña."""

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import sessions
from ..database import get_session
from ..dependencies import get_current_user, get_token
from ..models.user import User
from ..schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserResponse,
)
from ..services import auth as auth_service
from ..services import password_reset

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def registrar(
    payload: RegisterRequest,
    session: Session = Depends(get_session),
) -> User:
    try:
        return auth_service.registrar_usuario(session, payload.email, payload.password)
    except auth_service.EmailYaRegistradoError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El email ya está registrado",
        ) from None


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    session: Session = Depends(get_session),
) -> TokenResponse:
    try:
        token = auth_service.iniciar_sesion(session, payload.email, payload.password)
    except auth_service.CuentaBloqueadaError:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados intentos fallidos",
            headers={"Retry-After": str(sessions.LOCKOUT_TTL_SECONDS)},
        ) from None
    except auth_service.CredencialesInvalidasError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales inválidas",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    return TokenResponse(
        access_token=token,
        expires_in=sessions.SESSION_TTL_SECONDS,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    token: str = Depends(get_token),
    _usuario: User = Depends(get_current_user),
) -> Response:
    auth_service.cerrar_sesion(token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserResponse)
def perfil(usuario: User = Depends(get_current_user)) -> User:
    return usuario


@router.post("/forgot-password", status_code=status.HTTP_204_NO_CONTENT)
def olvide_password(
    payload: ForgotPasswordRequest,
    tareas: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
) -> Response:
    """Manda un enlace de recuperación si la cuenta existe.

    Responde 204 siempre, con o sin cuenta y con o sin cupo: el formulario no
    puede servir para averiguar qué emails están registrados.
    """
    email = auth_service.normalizar_email(payload.email)
    ip = request.client.host if request.client else "unknown"

    if password_reset.permitir_pedido(email, ip):
        usuario = session.scalar(
            select(User).where(User.email == email, User.is_active.is_(True))
        )
        if usuario is not None:
            token = password_reset.crear_token(usuario.id)
            # El SMTP puede tardar; no se hace esperar al que pide.
            tareas.add_task(password_reset.enviar_correo, usuario.email, token)

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def restablecer_password(
    payload: ResetPasswordRequest,
    session: Session = Depends(get_session),
) -> Response:
    usuario_id = password_reset.consumir_token(payload.token)
    if usuario_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El enlace venció o no es válido. Pedí uno nuevo.",
        )

    usuario = session.get(User, usuario_id)
    if usuario is None or not usuario.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El enlace venció o no es válido. Pedí uno nuevo.",
        )

    auth_service.cambiar_password(session, usuario, payload.password)
    # Cerrar sesiones abiertas y liberar el bloqueo por intentos fallidos:
    # quien recupera la cuenta tiene que poder entrar enseguida.
    sessions.revocar_todas_las_sesiones(usuario_id)
    sessions.limpiar_fallos(usuario.email)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
