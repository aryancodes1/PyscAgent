import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

from . import auth, helplines, journal
from .auth import StoreDep, UserDep
from .config import get_settings
from .conversation import Conversation
from .embed import Embedder
from .knowledge import Knowledge
from .llm import LLM
from .mail import Mailer
from .memory import Memory
from .store import Store

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    app.state.store = Store(settings)
    app.state.llm = LLM(settings)
    app.state.mailer = Mailer(settings)
    app.state.embedder = Embedder(settings)
    app.state.library = Knowledge(app.state.store, app.state.embedder)
    app.state.memory = Memory(app.state.store, app.state.llm, app.state.embedder, app.state.library)
    # Load the embedding model now, so the first conversation doesn't wait for it.
    warm_up = asyncio.create_task(app.state.embedder.query("hello"))
    yield
    warm_up.cancel()
    await app.state.llm.close()
    await app.state.store.close()


app = FastAPI(title="Psychology agent", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(journal.router)


@app.middleware("http")
async def same_site_only(request: Request, call_next):
    """The login cookie is sent automatically, so refuse changes asked for by other sites."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin not in get_settings().origins:
        return JSONResponse({"detail": "Not allowed from this address."}, status_code=403)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(PyMongoError)
async def database_down(request: Request, error: PyMongoError):
    log.error("MongoDB: %s", error)
    return JSONResponse(
        {"detail": "The database can't be reached. Check MONGODB_URI and Atlas network access."}, status_code=503)


@app.get("/api/health")
async def health(store: StoreDep):
    settings = get_settings()
    return {
        "agent": settings.agent_name,
        "groq": bool(settings.groq_api_key),
        "deepgram": bool(settings.deepgram_api_key),
        "mongodb": await store.ping(),
    }


@app.get("/api/helplines")
async def get_helplines(country: str = ""):
    return helplines.for_country(country)


@app.post("/api/talk")
async def talk_ticket(user: UserDep, store: StoreDep):
    """For the first message on /ws/talk. Works for one minute."""
    return {"ticket": store.talk_ticket(user)}


@app.websocket("/ws/talk")
async def talk(ws: WebSocket):
    state = ws.app.state
    # Browsers don't apply CORS to WebSockets, so check the origin here.
    if (origin := ws.headers.get("origin")) and origin not in state.settings.origins:
        await ws.close(1008)
        return
    await ws.accept()
    try:
        hello = await asyncio.wait_for(ws.receive_json(), 10)
        voice, tz, topic = bool(hello.get("voice")), str(hello.get("tz") or ""), str(hello.get("topic") or "")
        user = await state.store.ticket_user(str(hello.get("ticket") or ""))
    except WebSocketDisconnect:
        return
    except PyMongoError:
        await ws.close(4503, "database")
        return
    except (TimeoutError, AttributeError, KeyError, TypeError, ValueError):
        await ws.close(4400, "bad start")
        return
    if not user:
        await ws.close(4401, "log in")
        return
    if not state.settings.groq_api_key:
        await ws.close(4503, "groq key")
        return
    await Conversation(ws, state.settings, state.memory, state.llm, user, tz[:60], topic[:200]).run(voice)
