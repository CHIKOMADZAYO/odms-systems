"""This file handles the Middleware aspect"""

from fastapi import FastAPI, Request
from fastapi.middleware.httpsredirect import HTTPSRedirectMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
import time


app=FastAPI()

@app.middleware("http")
async def process_time_header(request: Request, call_next):
    start_time = time.perf_counter()
    response = await call_next(request)
    process_time = time.perf_counter() - start_time
    response.headers["X-Process-Time"] = str(process_time)
    return response


@app.middleware("http")
async def validate_request(request:Request,call_next):
    """This function acts as an API Gateway such that all request must pass through it first.
       
       What does this function do:
        -
    """
    pass



