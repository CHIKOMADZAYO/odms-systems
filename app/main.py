from fastapi import FastAPI

from .routers import auth, dashboard, payments, rider, webhooks
from .services.security import add_security_middleware

app = FastAPI(title="Mombasa ODMS")
add_security_middleware(app)

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(payments.router)
app.include_router(rider.router)
app.include_router(webhooks.router)
