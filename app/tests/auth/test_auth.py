import datetime
import os
import unittest

import jwt

os.environ.setdefault("SECRET_KEY", "test-only-secret-key-with-enough-entropy")

from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401 - registers all SQLModel tables and relationships
from app.database import get_session
from app.main import app
from app.models.users import User
from app.services.authentication import AuthHandler


class AuthenticationFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        def override_get_session():
            with Session(cls.engine) as session:
                yield session

        app.dependency_overrides[get_session] = override_get_session
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        app.dependency_overrides.clear()
        cls.engine.dispose()

    def setUp(self) -> None:
        SQLModel.metadata.drop_all(self.engine)
        SQLModel.metadata.create_all(self.engine)

    def register(self, **overrides):
        payload = {
            "username": "william",
            "email": "william@example.com",
            "password": "correct horse battery staple",
            "full_name": "William Test",
        }
        payload.update(overrides)
        return self.client.post("/auth/register", json=payload)

    def login(self, email="william@example.com", password="correct horse battery staple"):
        return self.client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )

    def test_register_creates_user_and_never_returns_password_hash(self) -> None:
        response = self.register()

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["email"], "william@example.com")
        self.assertEqual(body["role"], "customer")
        self.assertTrue(body["is_active"])
        self.assertNotIn("password", body)
        self.assertNotIn("password_hash", body)

        with Session(self.engine) as session:
            user = session.get(User, body["id"])
            self.assertIsNotNone(user)
            self.assertNotEqual(user.password_hash, "correct horse battery staple")
            self.assertTrue(AuthHandler().verify_password("correct horse battery staple", user.password_hash))

    def test_registration_rejects_duplicate_email_and_username(self) -> None:
        self.assertEqual(self.register().status_code, 201)

        duplicate_email = self.register(username="anotheruser")
        duplicate_username = self.register(email="another@example.com")

        self.assertEqual(duplicate_email.status_code, 409)
        self.assertEqual(duplicate_username.status_code, 409)

    def test_registration_validates_password_and_email(self) -> None:
        short_password = self.register(password="short")
        invalid_email = self.register(email="not-an-email")

        self.assertEqual(short_password.status_code, 422)
        self.assertEqual(invalid_email.status_code, 422)

    def test_login_returns_bearer_token_for_valid_credentials(self) -> None:
        self.assertEqual(self.register().status_code, 201)

        response = self.login()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["token_type"], "bearer")
        self.assertTrue(response.json()["access_token"])

    def test_login_rejects_unknown_email_and_wrong_password(self) -> None:
        self.assertEqual(self.register().status_code, 201)

        unknown_user = self.login(email="missing@example.com")
        wrong_password = self.login(password="a different password")

        self.assertEqual(unknown_user.status_code, 401)
        self.assertEqual(wrong_password.status_code, 401)
        self.assertEqual(unknown_user.json()["detail"], wrong_password.json()["detail"])

    def test_login_rejects_inactive_user(self) -> None:
        self.assertEqual(self.register().status_code, 201)
        with Session(self.engine) as session:
            user = session.exec(
                select(User).where(User.email == "william@example.com")
            ).first()
            user.is_active = False
            session.add(user)
            session.commit()

        response = self.login()

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"], "Account is inactive")

    def test_me_requires_valid_token_and_returns_safe_user_fields(self) -> None:
        self.assertEqual(self.register().status_code, 201)
        token = self.login().json()["access_token"]

        missing_token = self.client.get("/auth/me")
        authenticated = self.client.get(
            "/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
        malformed_token = self.client.get(
            "/auth/me", headers={"Authorization": "Bearer not-a-jwt"}
        )

        self.assertEqual(missing_token.status_code, 401)
        self.assertEqual(authenticated.status_code, 200)
        self.assertEqual(authenticated.json()["email"], "william@example.com")
        self.assertNotIn("password_hash", authenticated.json())
        self.assertEqual(malformed_token.status_code, 401)

    def test_me_rejects_expired_token(self) -> None:
        # Encode an explicit past expiry to exercise JWT expiry handling.

        expired_token = jwt.encode(
            {
                "sub": "1",
                "username": "william",
                "iat": datetime.datetime.now(datetime.timezone.utc)
                - datetime.timedelta(minutes=2),
                "exp": datetime.datetime.now(datetime.timezone.utc)
                - datetime.timedelta(minutes=1),
            },
            AuthHandler.secret,
            algorithm=AuthHandler.algorithm,
        )

        response = self.client.get(
            "/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Token has expired")

    def test_logout_requires_authentication_and_is_stateless(self) -> None:
        self.assertEqual(self.register().status_code, 201)
        token = self.login().json()["access_token"]

        unauthenticated = self.client.post("/auth/logout")
        logout = self.client.post(
            "/auth/logout", headers={"Authorization": f"Bearer {token}"}
        )
        token_remains_valid = self.client.get(
            "/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

        self.assertEqual(unauthenticated.status_code, 401)
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(token_remains_valid.status_code, 200)
        self.assertIn("discard", logout.json()["message"])


if __name__ == "__main__":
    unittest.main()



