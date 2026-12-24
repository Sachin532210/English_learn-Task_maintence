"""SAISH — FastAPI application entry point.

Run locally:  uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.ai.llm import LLMClient
from app.ai.speech import SpeechService
from app.auth import LoginThrottle
from app.brain import Brain
from app.config import PROJECT_ROOT, Settings, get_settings
from app.database import init_db, make_engine, make_session_factory
from app.notifier import Notifier
from app.routers import api as api_router
from app.routers import auth as auth_router
from app.routers import webhook as webhook_router
from app.scheduler import Scheduler
from app.whatsapp import WhatsAppClient

STATIC_DIR = PROJECT_ROOT / "app" / "static"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("saish")


def create_app(settings_override: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings: Settings = settings_override or getattr(app.state, "settings_override", None) or get_settings()
        settings.ensure_dirs()
        engine = make_engine(settings)
        await init_db(engine)
        session_factory = make_session_factory(engine)

        llm = LLMClient(settings)
        speech = SpeechService(settings, llm)
        whatsapp = WhatsAppClient(settings)
        notifier = Notifier(settings, whatsapp, speech)
        brain = Brain(settings, llm, speech)
        scheduler = Scheduler(session_factory, settings, notifier)

        app.state.settings = settings
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.llm = llm
        app.state.speech = speech
        app.state.whatsapp = whatsapp
        app.state.notifier = notifier
        app.state.brain = brain
        app.state.scheduler = scheduler
        app.state.login_throttle = LoginThrottle()

        stop_event = asyncio.Event()
        app.state.stop_event = stop_event
        scheduler_task: asyncio.Task | None = None
        if settings.scheduler_enabled:
            scheduler_task = asyncio.create_task(scheduler.run_forever(stop_event))
        log.info(
            "SAISH is up — mode: llm=%s whatsapp=%s tts=%s scheduler=%s",
            "live" if settings.llm_enabled else "demo",
            "live" if settings.whatsapp_live else "demo",
            settings.tts_active, settings.scheduler_enabled,
        )
        try:
            yield
        finally:
            stop_event.set()
            if scheduler_task is not None:
                scheduler_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await scheduler_task
            await engine.dispose()

    app = FastAPI(
        title="SAISH — English tutor & life assistant on WhatsApp",
        version="2.0.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
    )

    app.include_router(webhook_router.router)
    app.include_router(auth_router.router)
    app.include_router(api_router.router)

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def index():
        # Built React app (frontend/ -> npm run build -> app/static/app/).
        file = STATIC_DIR / "app" / "index.html"
        if file.is_file():
            return FileResponse(file, headers={"Cache-Control": "no-cache"})
        return Response(
            "<h1>SAISH</h1><p>The React dashboard hasn't been built yet. "
            "Run <code>npm install &amp;&amp; npm run build</code> inside <code>frontend/</code>.</p>",
            media_type="text/html",
        )

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        ico = STATIC_DIR / "favicon.svg"
        if ico.is_file():
            return FileResponse(ico, media_type="image/svg+xml")
        return Response(status_code=204)

    @app.get("/health", include_in_schema=False)
    async def health():
        s = app.state.settings
        return {
            "status": "ok",
            "llm": s.llm_enabled,
            "whatsapp": s.whatsapp_live,
            "tts": s.tts_active,
        }

    return app


app = create_app()
