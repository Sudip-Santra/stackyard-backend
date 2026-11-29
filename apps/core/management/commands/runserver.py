"""
`runserver` that takes its default host/port from settings (HOST / PORT env).

    python manage.py runserver                 -> HOST:PORT from .env
    python manage.py runserver 127.0.0.1:9000  -> explicit address wins
"""

from django.conf import settings
from django.contrib.staticfiles.management.commands.runserver import (
    Command as StaticfilesRunserverCommand,
)


class Command(StaticfilesRunserverCommand):
    default_addr = settings.RUNSERVER_HOST
    default_port = settings.RUNSERVER_PORT
