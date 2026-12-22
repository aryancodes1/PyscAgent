"""Accounts: email and password, with the login kept in a cookie that page scripts can't read."""

import asyncio
import logging
import time
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints
from pymongo.errors import DuplicateKeyError

from . import guard
from .mail import MailError
from .store import CODE_MINUTES, SESSION_DAYS, Store, User

COOKIE = "session"
MAX_TRIES, TRY_WINDOW_S = 8, 900
SENDS_PER_EMAIL, SENDS_PER_IP = 5, 20  # an hour

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api")
# OWASP's lighter setting: 19 MB a login instead of 64, so a small server copes.
hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
# Checked when an address has no account, so both cases take the same time.
_DECOY = hasher.hash("no such account")
_failures: dict[str, list[float]] = {}
_sends: dict[str, list[float]] = {}

Email = Annotated[EmailStr, AfterValidator(lambda e: e.strip().lower()), StringConstraints(max_length=254)]
Password = Annotated[str, StringConstraints(min_length=10, max_length=200)]
Clean = AfterValidator(guard.clean)
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60), Clean]


class ProfileIn(BaseModel):
    name: Short = ""
    pronouns: Short = ""
    country: Annotated[str, StringConstraints(pattern=r"^([A-Z]{2})?$")] = ""
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600), Clean] = ""
    remember: bool = True


class SignUp(BaseModel):
    email: Email
    password: Password
    name: Short = ""
    country: Annotated[str, StringConstraints(pattern=r"^([A-Z]{2})?$")] = ""
    remember: bool = True
    # Both boxes must be ticked to begin.
    is_adult: bool
    understands_ai: bool
    old_token: Annotated[str, Field(max_length=100)] = ""


class Verify(BaseModel):
    ticket: Annotated[str, Field(max_length=100)]
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{6}$")]


class Forgot(BaseModel):
    email: Email


class Reset(Verify):
    new: Password


class LogIn(BaseModel):
    email: Email
    password: Annotated[str, Field(max_length=200)]


class NewPassword(BaseModel):
    current: Annotated[str, Field(max_length=200)]
    new: Password


class Confirm(BaseModel):
    password: Annotated[str, Field(max_length=200)]


def get_store(request: Request) -> Store:
    return request.app.state.store


StoreDep = Annotated[Store, Depends(get_store)]


async def current_user(store: StoreDep, session: Annotated[str, Cookie()] = "") -> User:
    if session and (user := await store.session_user(session)):
        return user
    raise HTTPException(401, "Log in first.")


UserDep = Annotated[User, Depends(current_user)]


def public(user: User) -> dict:
    return {"email": user.email, **ProfileIn(**user.profile).model_dump()}


async def _matches(password_hash: str, password: str) -> bool:
    try:
        return await asyncio.to_thread(hasher.verify, password_hash, password)
    except VerificationError:
        return False


def _check_tries(key: str) -> None:
    recent = [t for t in _failures.get(key, []) if t > time.monotonic() - TRY_WINDOW_S]
    _failures[key] = recent
    if len(recent) >= MAX_TRIES:
        raise HTTPException(429, "Too many tries. Wait 15 minutes, then try again.")


async def _log_in(request: Request, response: Response, store: Store, user_id) -> None:
    response.set_cookie(
        COOKIE, await store.create_session(user_id), max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
        secure=request.app.state.settings.cookie_secure)


def _check_sends(key: str, most: int) -> None:
    """Stops the form from being used to flood someone's inbox."""
    recent = [t for t in _sends.get(key, []) if t > time.monotonic() - 3600]
    if len(recent) >= most:
        raise HTTPException(429, "Too many codes were asked for. Wait an hour, then try again.")
    _sends[key] = [*recent, time.monotonic()]


@router.post("/signup", status_code=202)
async def sign_up(body: SignUp, request: Request, store: StoreDep):
    """Emails a code. The account is made when the code comes back."""
    if not (body.is_adult and body.understands_ai):
        raise HTTPException(422, "Both confirmations are needed to begin.")
    _check_sends(request.client.host if request.client else "", SENDS_PER_IP)
    _check_sends(body.email, SENDS_PER_EMAIL)
    ticket, code = await store.start_code("signup", {
        "email": body.email,
        "password": await asyncio.to_thread(hasher.hash, body.password),
        "profile": ProfileIn(name=body.name, country=body.country, remember=body.remember).model_dump(),
        "old_token": body.old_token,
    })
    agent = request.app.state.settings.agent_name
    # The answer is the same either way, so the form can't be used to find out who has an account.
    if await store.find_login(body.email):
        subject = f"You already have a {agent} account"
        text = ("Someone, probably you, tried to create an account with this email address. "
                "You already have one, so log in with your password instead. If it wasn't you, nothing has changed.")
    else:
        subject = f"{code} is your {agent} code"
        text = (f"Your code is {code}\n\nEnter it on the sign-up page within {CODE_MINUTES} minutes. "
                "If you didn't ask for it, ignore this email and don't share the code.")
    return {"ticket": ticket, "emailed": await _email(request, body.email, subject, text)}


async def _email(request: Request, to: str, subject: str, text: str) -> bool:
    """False if no email account is set up, so the message was only printed."""
    mailer = request.app.state.mailer
    try:
        await mailer.send(to, subject, text)
    except MailError as e:
        log.error("Could not send email: %s", e)
        _sends[to].pop()
        raise HTTPException(502, "The code couldn't be sent. Check the email address, or try again later.") from None
    return mailer.ready


@router.post("/signup/verify", status_code=201)
async def verify(body: Verify, request: Request, response: Response, store: StoreDep):
    data = await store.finish_code("signup", body.ticket, body.code)
    if not data:
        raise HTTPException(400, "That code is wrong or too old. Check it, or ask for a new one.")
    try:
        user = await store.create_user(data["email"], data["password"], data["profile"])
    except DuplicateKeyError:
        raise HTTPException(409, "There is already an account with this email. Log in instead.") from None
    if data["old_token"] and (old := await store.take_old_profile(data["old_token"])):
        await store.save_profile(user, {k: old[k] for k in ("name", "pronouns", "country", "reason")
                                        if old.get(k) and not user.profile.get(k)})
        texts = [n["text"] for n in old.get("notes", [])]
        vectors = await request.app.state.embedder.passages(texts) if texts else []
        for note, vector in zip(old.get("notes", []), vectors or [None] * len(texts), strict=True):
            await store.save_memory(user, {"kind": "fact", "text": note["text"], "vector": vector}, at=note["at"])
    await _log_in(request, response, store, user.id)
    return public(user)


@router.post("/login")
async def log_in(body: LogIn, request: Request, response: Response, store: StoreDep):
    _check_tries(body.email)
    found = await store.find_login(body.email)
    if not await _matches(found[1] if found else _DECOY, body.password) or not found:
        _failures.setdefault(body.email, []).append(time.monotonic())
        raise HTTPException(401, "That email and password don't match.")
    _failures.pop(body.email, None)
    if hasher.check_needs_rehash(found[1]):
        await store.set_password(found[0], await asyncio.to_thread(hasher.hash, body.password))
    await _log_in(request, response, store, found[0])


@router.post("/password/forgot", status_code=202)
async def forgot_password(body: Forgot, request: Request, store: StoreDep):
    """Emails a code that allows a new password. Nothing changes until it comes back."""
    _check_sends(request.client.host if request.client else "", SENDS_PER_IP)
    _check_sends(body.email, SENDS_PER_EMAIL)
    ticket, code = await store.start_code("reset", {"email": body.email})
    agent = request.app.state.settings.agent_name
    # As with signing up, only the email says whether there is an account.
    if await store.find_login(body.email):
        subject = f"{code} is your {agent} code for a new password"
        text = (f"Your code is {code}\n\nEnter it within {CODE_MINUTES} minutes to choose a new password. "
                "If you didn't ask for it, ignore this email and don't share the code. Your password stays the same.")
    else:
        subject = f"There is no {agent} account with this address"
        text = ("Someone, probably you, asked for a new password with this email address, but it has no account. "
                "Try another address, or create an account. If it wasn't you, ignore this email.")
    return {"ticket": ticket, "emailed": await _email(request, body.email, subject, text)}


@router.post("/password/reset", status_code=204)
async def reset_password(body: Reset, store: StoreDep):
    data = await store.finish_code("reset", body.ticket, body.code)
    found = data and await store.find_login(data["email"])
    if not found:
        raise HTTPException(400, "That code is wrong or too old. Check it, or ask for a new one.")
    await store.set_password(found[0], await asyncio.to_thread(hasher.hash, body.new))
    await store.end_all_sessions(found[0])  # whoever else was logged in is out now
    _failures.pop(data["email"], None)


@router.post("/logout", status_code=204)
async def log_out(response: Response, store: StoreDep, session: Annotated[str, Cookie()] = ""):
    if session:
        await store.end_session(session)
    response.delete_cookie(COOKIE)


@router.get("/me")
async def me(user: UserDep):
    return public(user)


@router.patch("/me")
async def update_me(body: ProfileIn, user: UserDep, store: StoreDep):
    await store.save_profile(user, body.model_dump(exclude_unset=True))
    return public(user)


@router.post("/me/password", status_code=204)
async def change_password(body: NewPassword, user: UserDep, store: StoreDep, session: Annotated[str, Cookie()]):
    _check_tries(user.email)
    if not await _matches(await store.password_hash(user), body.current):
        _failures.setdefault(user.email, []).append(time.monotonic())
        raise HTTPException(403, "Your current password is not right.")
    await store.set_password(user.id, await asyncio.to_thread(hasher.hash, body.new))
    await store.end_other_sessions(user, session)


@router.post("/me/delete", status_code=204)
async def delete_me(body: Confirm, user: UserDep, store: StoreDep, response: Response):
    _check_tries(user.email)
    if not await _matches(await store.password_hash(user), body.password):
        _failures.setdefault(user.email, []).append(time.monotonic())
        raise HTTPException(403, "That password is not right.")
    await store.delete_user(user)
    response.delete_cookie(COOKIE)
