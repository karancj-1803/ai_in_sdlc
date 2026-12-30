"""Application settings."""

import logging

from fastapi import APIRouter, HTTPException

from app.api.schemas import SettingsUpdateRequest
from app.core.settings_store import SettingsValidationError, settings_store

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/v1/settings")
def get_application_settings():
    return settings_store.public_settings()


@router.put("/api/v1/settings")
def update_application_settings(request: SettingsUpdateRequest):
    try:
        return settings_store.update(request.values, request.clear_secrets)
    except SettingsValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"message": str(exc), "errors": exc.errors},
        ) from exc
    except OSError as exc:
        logger.exception("Could not persist application settings")
        raise HTTPException(
            status_code=500, detail="Settings could not be saved to the local environment file."
        ) from exc
