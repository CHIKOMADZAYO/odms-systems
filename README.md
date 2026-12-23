# Mombasa ODMS server

## Database migrations

With the server virtual environment active, apply the checked-in schema migration with:

```powershell
python -m alembic upgrade head
```

After changing SQLModel tables, generate a migration, inspect the generated file, then apply it:

```powershell
python -m alembic revision --autogenerate -m "describe the schema change"
python -m alembic upgrade head
```

The migration environment reads `DATABASE_URL` from `.env` or the process environment. It defaults to the local `mombasa_odms.db` SQLite database.
