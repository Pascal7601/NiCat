"""Local Compose network only. Never deploy this module to production."""
from .local import *  # noqa: F403,F401

DEBUG = False
ALLOWED_HOSTS = ["backend", "localhost", "127.0.0.1"]
