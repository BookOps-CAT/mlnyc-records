"""Manage interactions with NYPL Platform API."""

from __future__ import annotations

import logging
import os
from types import TracebackType
from typing import Any, Self

from bookops_nypl_platform import PlatformSession, PlatformToken

logger = logging.getLogger(__name__)


class PlatformManager:
    """Search Sierra for MLN records by control number."""

    def __init__(self) -> None:
        """Initialize manager with token."""
        self.platform_token = PlatformToken(
            client_id=os.environ["NYPL_PLATFORM_CLIENT"],
            client_secret=os.environ["NYPL_PLATFORM_SECRET"],
            oauth_server=os.environ["NYPL_PLATFORM_OAUTH"],
        )
        self.session: PlatformSession | None = None

    def __enter__(self) -> Self:
        """Open PlatformManager as a context manager."""
        self.session = PlatformSession(authorization=self.platform_token)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Close PlatformManager context manager."""
        self.session.close()

    def search_platform_bibs(self, control_number: str) -> dict[str, Any]:
        """Search NYPL Platform for a MLN control number."""
        response = self.session.search_controlNos(control_number)
        data = response.json()
        return data["data"]
