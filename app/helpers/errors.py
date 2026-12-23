"""The module contains custom error classes for handling specific exceptions in the application."""

from fastapi import HTTPException, status
import logging

logging.basicConfig(level=logging.INFO)

class DarajaAPIError(HTTPException):
    """"""
    pass    


class PaymentNotFoundError(HTTPException):
    pass

class OrderNotFoundError(HTTPException):
    pass


class UnauthorizedError(HTTPException):
    pass


class InvalidInputError(HTTPException):
    pass

class PaymentAlreadyProcessedError(HTTPException):
    pass

class PaymentAmountMismatchError(HTTPException):
    pass

class CallbackProcessingError(HTTPException):
    pass


class PaymentReconciliationError(HTTPException):
    pass

class InvalidTokenError(HTTPException):
    pass


class UserNotFoundError(HTTPException):
    pass


class UserAlreadyExistsError(HTTPException):
    pass


class InactiveUserError(HTTPException):
    pass


class InvalidCredentialsError(HTTPException):
    pass


class AuthenticationError(HTTPException):
    pass

class BadRequestError(HTTPException):
    pass


class InternalServerError(HTTPException):
    pass

