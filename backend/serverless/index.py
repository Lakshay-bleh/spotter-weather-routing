# Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
"""Vercel entry point: exposes the Django WSGI app as `app`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from weatherroute.wsgi import application as app  # noqa: E402,F401
