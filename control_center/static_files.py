# control_center/static_files.py
# -*- coding: utf-8 -*-
"""Statische Dateien, die der Browser vor jeder Nutzung auf Änderungen prüft."""

from __future__ import annotations

from fastapi.staticfiles import StaticFiles
from starlette.responses import Response


class RevalidatedStaticFiles(StaticFiles):
    """Ergänzt `Cache-Control: no-cache`.

    Ohne diese Angabe schätzt der Browser selbst, wie lange er eine Datei behält,
    und zeigt nach einem Update noch alte Skripte. „no-cache“ erlaubt das Speichern,
    verlangt aber eine Rückfrage; Unverändertes beantwortet der Server mit 304.
    """

    def file_response(self, *args, **kwargs) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response
