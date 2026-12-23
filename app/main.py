from fastapi import FastAPI
from .routers import auth, dashboard, rider, webhooks

app = FastAPI(title="Mombasa ODMS")
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(rider.router)
app.include_router(webhooks.router)
