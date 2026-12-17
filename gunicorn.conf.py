"""Gunicorn configuration for a small Linux-hosted Flask service."""
import os

bind = "0.0.0.0:" + os.environ.get("PORT", "8000")
workers = int(os.environ.get("WEB_CONCURRENCY", "1"))
timeout = 60
accesslog = "-"
errorlog = "-"
preload_app = True
raw_env = ["APP_ENV=production"]
