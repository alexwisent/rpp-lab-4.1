"""Точка входа для gunicorn: gunicorn -c gunicorn.conf.py wsgi:app"""

from library.adapters.web import create_app

app = create_app()
