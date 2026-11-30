"""The bot's small web server: GET /healthz answers 200 once connected to
Discord, and 503 before. Railway waits for it before treating a deploy as
live, so a version that fails to connect never replaces the one that
works.

Railway sets PORT; without it (running locally) nothing is served.
"""

import logging
import os

from aiohttp import web

log = logging.getLogger("health")

COMMIT = (os.environ.get("RAILWAY_GIT_COMMIT_SHA") or "local")[:7]


async def serve(client):
    port = os.environ.get("PORT")
    if not port:
        return

    async def healthz(request):
        ready = client.is_ready()
        return web.json_response(
            {"ready": ready, "commit": COMMIT,
             "started": client.started_at.isoformat()},
            status=200 if ready else 503,
        )

    app = web.Application()
    app.router.add_get("/healthz", healthz)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(port)).start()
    log.info(f"serving /healthz on :{port}")
