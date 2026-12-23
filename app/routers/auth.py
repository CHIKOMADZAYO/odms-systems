from fastapi import APIRouter,Depends, HTTPException, status
from app.services.authentication import AuthHandler

router = APIRouter()
auth_handler = AuthHandler()

@router.post("/register")
async def register():
    return {"message": "Register endpoint"}

@router .post("/login")
async def login():
    return {"message": "Login endpoint"}


@router.post("/logout")
async def logout():
    return {"message": "Logout endpoint"}




