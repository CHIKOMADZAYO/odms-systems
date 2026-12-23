from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models.users import User
from app.schema.users import UserCreate, UserRead, UserUpdate
from app.services.authentication import AuthHandler


class UserService:
    def __init__(self) -> None:
        self.auth_handler = AuthHandler()

    def get_user_by_email(self, email: str, database: Session) -> User:
        user = database.exec(select(User).where(User.email == email)).first()
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        return user

    def get_user_by_id(self, user_id: int, database: Session) -> User:
        user = database.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        return user

    def create_user(self, user: UserCreate, database: Session) -> JSONResponse:
        if database.exec(select(User).where(User.email == str(user.email))).first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User with this email already exists")
        if database.exec(select(User).where(User.username == user.username)).first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User with this username already exists")

        new_user = User(
            username=user.username,
            email=str(user.email),
            password_hash=self.auth_handler.get_password_hash(user.password),
            full_name=user.full_name,
        )
        database.add(new_user)
        try:
            database.commit()
            database.refresh(new_user)
        except IntegrityError as exc:
            database.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email or username already exists",
            ) from exc
        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content=UserRead.model_validate(new_user).model_dump(mode="json"),
        )

    def update_user(self, user_id: int, updated_user: UserUpdate, database: Session) -> JSONResponse:
        existing_user = self.get_user_by_id(user_id, database)
        changes = updated_user.model_dump(exclude_unset=True)
        for field in ("email", "username"):
            value = changes.get(field)
            if value is not None:
                if field == "email":
                    value = str(value)
                    changes[field] = value
                if value != getattr(existing_user, field):
                    duplicate = database.exec(
                        select(User).where(getattr(User, field) == value, User.id != user_id)
                    ).first()
                    if duplicate is not None:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"User with this {field} already exists",
                        )
        for field, value in changes.items():
            setattr(existing_user, field, value)
        database.add(existing_user)
        try:
            database.commit()
            database.refresh(existing_user)
        except IntegrityError as exc:
            database.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email or username already exists",
            ) from exc
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=UserRead.model_validate(existing_user).model_dump(mode="json"),
        )

    def delete_user(self, user_id: int, database: Session) -> JSONResponse:
        existing_user = self.get_user_by_id(user_id, database)
        username = existing_user.username
        database.delete(existing_user)
        database.commit()
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"message": f"User {username} deleted successfully"},
        )
