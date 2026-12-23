from fastapi import status, HTTPException
from server.app.models.users import User
from sqlmodel import select, Session
from fastapi.responses import JSONResponse    



class UserService:

    async  def get_user_by_email(self, email: str,database: Session):
        """Retrieve a user by email from the database.
            Args:
                email (str): The email of the user to retrieve.
                database (Session): The database session.
            Returns:
                User: The retrieved user object.
        """
        user = database.exec(select(User).where(User.email == email)).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )
        return user

    async def get_user_by_id(self, user_id: int,database: Session):
        """Retrieve a user by ID from the database.
            Args:
                user_id (int): The ID of the user to retrieve.
                database (Session): The database session.
            Returns:
                User: The retrieved user object.
        """
        user = database.exec(select(User).where(User.id == user_id)).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )
        return user

    async def create_user(self, user: User,database: Session):
        """Create a new user in the database.
            Args:
                user (User): The user object to be created.
                database (Session): The database session.
            Returns:
                User: The created user object.
        """
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User data is required"
            )
        # Check if the email already exists
        existing_user = database.exec(select(User).where(User.email == user.email)).first()
        if existing_user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User with this email already exists"
            )
        new_user = User(
            username=user.username,
            email=user.email,
            password=user.password,
            full_name=user.full_name,
            role=user.role,
            is_active=user.is_active
        )

        database.add(new_user)
        database.commit()
        database.refresh(new_user)
        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content=new_user.dict()
        )

    async def update_user(self, user_id: int, updated_user: User,database: Session):
        """Update an existing user in the database.
                Args:
                    user_id (int): The ID of the user to update.
                    updated_user (User): The updated user object.
                    database (Session): The database session.
                Returns:
                    User: The updated user object.
        """
        # existing_user = database.exec(select(User).where(User.id == user_id)).first()
        existing_user = await self.get_user_by_id(user_id, database)
        if not existing_user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )
        existing_user.username = updated_user.username or existing_user.username
        existing_user.email = updated_user.email or existing_user.email
        existing_user.full_name = updated_user.full_name or existing_user.full_name
        existing_user.role = updated_user.role or existing_user.role
        existing_user.is_active = updated_user.is_active if updated_user.is_active is not None else existing_user.is_active

        database.add(existing_user)
        database.commit()
        database.refresh(existing_user)
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=existing_user.dict()
        )     




    async def delete_user(self, user_id: int,database: Session):
        """Delete a user from the database.
            Args:
                user_id (int): The ID of the user to delete.
                database (Session): The database session.
            Returns:
                JSONResponse: A response indicating the deletion status.
        """
        existing_user = await self.get_user_by_id(user_id, database)
        if not existing_user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )
        database.delete(existing_user)
        database.commit()
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"message": f"User  of {existing_user.username} deleted successfully"}
        )





