from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlmodel import Session, select

from app.database import get_session
from app.models.users import User
from app.schema.users import Token, UserCreate, UserLogin, UserRead
from app.services.authentication import AuthHandler
from app.services.user import UserService

router = APIRouter(prefix="/auth", tags=["Authentication"])
auth_handler = AuthHandler()
user_service = UserService()
bearer_scheme = HTTPBearer(auto_error=False)

def get_current_user(
    auth: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    database: Session = Depends(get_session),
) -> User:
    if auth is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token_data = auth_handler.decode_token(auth.credentials)
    user = database.get(User, token_data["user_id"])
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(user: UserCreate, database: Session = Depends(get_session)):
    return user_service.create_user(user, database)


@router.post("/login", response_model=Token)
def login(credentials: UserLogin, database: Session = Depends(get_session)) -> Token:
    user = database.exec(
        select(User).where(User.email == str(credentials.email))
    ).first()
    if (
        user is None
        or not auth_handler.verify_password(credentials.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive",
        )
    return Token(access_token=auth_handler.encode_token(user.id, user.username))

@router.get("/me", response_model=UserRead)
def read_current_user(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(_: User = Depends(get_current_user)) -> dict[str, str]:
    """Stateless bearer tokens are revoked by the client discarding them."""
    return {"message": "Logged out; discard the access token on the client"}
