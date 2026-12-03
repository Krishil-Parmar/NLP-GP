"""``uv run python -m backend`` → serve the Jeff demo API under uvicorn.

Velm serves this same app from a Lambda behind the Lambda Web Adapter
(ADR 021). Locally, uvicorn is the whole story.
"""

from __future__ import annotations

import uvicorn

from backend.app import create_app
from backend.config import Settings


def main() -> None:
    settings = Settings()
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_level="info",
        # SSE: no proxy here buffers, but keep the connection alive while Jeff
        # thinks between tool rounds.
        timeout_keep_alive=300,
    )


if __name__ == "__main__":
    main()
