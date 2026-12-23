from fastapi import APIRouter,Depends, HTTPException, status
from app.services.authentication import AuthHandler

auth = APIRouter()
auth_handler = AuthHandler()

@auth.post("/register")
async def register():
    return {"message": "Register endpoint"}

@auth.post("/login")
async def login():
    return {"message": "Login endpoint"}


@auth.post("/logout")
async def logout():
    return {"message": "Logout endpoint"}




