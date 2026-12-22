"""MongoDB. Personal fields are encrypted here and nowhere else.

In the clear: ids, times, counts. Encrypted: email, profile, messages, titles,
summaries, moods, memories, check-ins and plans.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient

from .config import Settings
from .crypto import Vault, lock, open_

SESSION_DAYS = 30
CODE_MINUTES = 10
CODE_TRIES = 5
TICKET_SECONDS = 60


def now() -> datetime:
    return datetime.now(UTC)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class User:
    id: ObjectId
    key: bytes = field(repr=False)
    email: str
    profile: dict
    created_at: datetime

    def lock(self, value, place: str) -> bytes:
        return lock(self.key, value, f"{self.id}:{place}")

    def open(self, data: bytes, place: str):
        return open_(self.key, data, f"{self.id}:{place}")


class Store:
    def __init__(self, settings: Settings):
        self.vault = Vault(settings.encryption_key)
        self.client = AsyncMongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000, tz_aware=True)
        self.db = self.client[settings.mongodb_db]
        self._indexed = False

    async def ping(self) -> bool:
        try:
            await self.client.admin.command("ping")
            return True
        except Exception:
            return False

    async def close(self) -> None:
        await self.client.close()

    async def ensure_indexes(self) -> None:
        if self._indexed:
            return
        await self.db.users.create_index("email_code", unique=True)
        await self.db.sessions.create_index("token_hash", unique=True)
        await self.db.sessions.create_index("expires_at", expireAfterSeconds=0)
        await self.db.signups.create_index("expires_at", expireAfterSeconds=0)
        await self.db.conversations.create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)])
        await self.db.messages.create_index([("conversation_id", ASCENDING), ("seq", ASCENDING)], unique=True)
        await self.db.messages.create_index("user_id")
        await self.db.memories.create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)])
        await self.db.days.create_index([("user_id", ASCENDING), ("date", ASCENDING)], unique=True)
        self._indexed = True

    # ---- accounts --------------------------------------------------------

    def _user(self, doc: dict) -> User:
        key = self.vault.unlock(doc["key"], str(doc["_id"]))
        user = User(doc["_id"], key, "", {}, doc["created_at"])
        user.email = user.open(doc["email"], "email")
        user.profile = user.open(doc["profile"], "profile")
        return user

    async def create_user(self, email: str, password_hash: str, profile: dict) -> User:
        """Raises DuplicateKeyError if the address is taken."""
        await self.ensure_indexes()
        user_id = ObjectId()
        key, locked = self.vault.new_key(str(user_id))
        user = User(user_id, key, email, profile, now())
        await self.db.users.insert_one({
            "_id": user_id,
            "email_code": self.vault.lookup(email),
            "password": password_hash,
            "key": locked,
            "email": user.lock(email, "email"),
            "profile": user.lock(profile, "profile"),
            "created_at": user.created_at,
        })
        return user

    async def start_code(self, purpose: str, data: dict) -> tuple[str, str]:
        """Holds a sign-up or password reset until its emailed code comes back.
        Returns a ticket for this browser, and the code."""
        await self.ensure_indexes()
        ticket, code = secrets.token_urlsafe(32), f"{secrets.randbelow(10**6):06}"
        signup_id = _hash(ticket)
        key, locked = self.vault.new_key(signup_id)
        await self.db.signups.insert_one({
            "_id": signup_id, "purpose": purpose, "key": locked, "data": lock(key, {**data, "code": code}, f"signup:{signup_id}"),
            "tries": 0, "expires_at": now() + timedelta(minutes=CODE_MINUTES)})
        return ticket, code

    async def finish_code(self, purpose: str, ticket: str, code: str) -> dict | None:
        """The held data if the code is right. Each ticket allows a few tries and works once."""
        signup_id = _hash(ticket)
        doc = await self.db.signups.find_one_and_update(
            {"_id": signup_id, "purpose": purpose, "tries": {"$lt": CODE_TRIES}, "expires_at": {"$gt": now()}},
            {"$inc": {"tries": 1}})
        if not doc:
            return None
        data = open_(self.vault.unlock(doc["key"], signup_id), doc["data"], f"signup:{signup_id}")
        if not hmac.compare_digest(data.pop("code"), code):
            return None
        used = await self.db.signups.delete_one({"_id": signup_id})
        return data if used.deleted_count else None

    async def find_login(self, email: str) -> tuple[ObjectId, str] | None:
        doc = await self.db.users.find_one({"email_code": self.vault.lookup(email)}, {"password": 1})
        return (doc["_id"], doc["password"]) if doc else None

    async def password_hash(self, user: User) -> str:
        return (await self.db.users.find_one({"_id": user.id}, {"password": 1}))["password"]

    async def set_password(self, user_id: ObjectId, password_hash: str) -> None:
        await self.db.users.update_one({"_id": user_id}, {"$set": {"password": password_hash}})

    async def save_profile(self, user: User, changes: dict) -> None:
        user.profile = {**user.profile, **changes}
        await self.db.users.update_one({"_id": user.id}, {"$set": {"profile": user.lock(user.profile, "profile")}})

    async def delete_user(self, user: User) -> None:
        # The key goes first: from then on, anything left behind can't be read.
        await self.db.users.delete_one({"_id": user.id})
        for name in ("sessions", "messages", "conversations", "memories", "days", "overviews"):
            await self.db[name].delete_many({"user_id": user.id})

    async def create_session(self, user_id: ObjectId) -> str:
        token = secrets.token_urlsafe(32)
        await self.db.sessions.insert_one({
            "token_hash": _hash(token), "user_id": user_id, "expires_at": now() + timedelta(days=SESSION_DAYS)})
        return token

    async def session_user(self, token: str) -> User | None:
        session = await self.db.sessions.find_one({"token_hash": _hash(token), "expires_at": {"$gt": now()}})
        doc = session and await self.db.users.find_one({"_id": session["user_id"]})
        return self._user(doc) if doc else None

    def talk_ticket(self, user: User) -> str:
        """Opens the conversation socket, which can be on another site where the login cookie isn't sent."""
        return self.vault.ticket({"user": str(user.id), "until": now().timestamp() + TICKET_SECONDS})

    async def ticket_user(self, ticket: str) -> User | None:
        data = self.vault.read_ticket(ticket)
        if not data or data["until"] < now().timestamp():
            return None
        doc = await self.db.users.find_one({"_id": ObjectId(data["user"])})
        return self._user(doc) if doc else None

    async def end_session(self, token: str) -> None:
        await self.db.sessions.delete_one({"token_hash": _hash(token)})

    async def end_all_sessions(self, user_id: ObjectId) -> None:
        await self.db.sessions.delete_many({"user_id": user_id})

    async def end_other_sessions(self, user: User, token: str) -> None:
        await self.db.sessions.delete_many({"user_id": user.id, "token_hash": {"$ne": _hash(token)}})

    async def take_old_profile(self, token: str) -> dict | None:
        """Version 1 kept unencrypted profiles without accounts. Removes one and returns it."""
        return await self.db.profiles.find_one_and_delete({"token_hash": _hash(token)})

    # ---- conversations ---------------------------------------------------

    def _conversation(self, user: User, doc: dict) -> dict:
        return {
            "id": str(doc["_id"]),
            "started_at": doc["started_at"],
            "updated_at": doc["updated_at"],
            "messages": doc["messages"],
            "reflected": doc["reflected"],
            "compacted": doc["compacted"],
            "ended": doc.get("ended", False),
            **user.open(doc["data"], f"conversation:{doc['_id']}"),
        }

    async def create_conversation(self, user: User) -> str:
        await self.ensure_indexes()
        conversation_id, at = ObjectId(), now()
        await self.db.conversations.insert_one({
            "_id": conversation_id, "user_id": user.id, "started_at": at, "updated_at": at,
            "messages": 0, "reflected": False, "compacted": 0,
            "data": user.lock({}, f"conversation:{conversation_id}"),
        })
        return str(conversation_id)

    async def conversations(self, user: User, limit: int = 50, before: datetime | None = None, **match) -> list[dict]:
        query = {"user_id": user.id, "messages": {"$gt": 0}, **match}
        if before:
            query["updated_at"] = {"$lt": before}
        cursor = self.db.conversations.find(query).sort("updated_at", DESCENDING).limit(limit)
        return [self._conversation(user, doc) async for doc in cursor]

    async def conversation(self, user: User, conversation_id: str) -> dict | None:
        if not ObjectId.is_valid(conversation_id):
            return None
        doc = await self.db.conversations.find_one({"_id": ObjectId(conversation_id), "user_id": user.id})
        return self._conversation(user, doc) if doc else None

    async def update_conversation(self, user: User, conversation_id: str, data: dict | None = None, **plain) -> None:
        """Adds to the encrypted part (data) and sets plain fields."""
        changes = dict(plain)
        if data:
            doc = await self.db.conversations.find_one({"_id": ObjectId(conversation_id), "user_id": user.id})
            if not doc:
                return
            place = f"conversation:{conversation_id}"
            changes["data"] = user.lock({**user.open(doc["data"], place), **data}, place)
        await self.db.conversations.update_one({"_id": ObjectId(conversation_id), "user_id": user.id}, {"$set": changes})

    async def delete_conversation(self, user: User, conversation_id: str) -> None:
        if ObjectId.is_valid(conversation_id):
            mine = {"user_id": user.id, "conversation_id": ObjectId(conversation_id)}
            await self.db.messages.delete_many(mine)
            await self.db.memories.delete_many(mine)
            await self.db.conversations.delete_one({"_id": ObjectId(conversation_id), "user_id": user.id})
            await self.db.overviews.delete_one({"_id": user.id})  # it may repeat what was in there

    async def save_message(self, user: User, conversation_id: str, message: dict) -> None:
        """Adds a message, or replaces it if it was cut short after being saved."""
        where = {"conversation_id": ObjectId(conversation_id), "seq": message["seq"]}
        body = user.lock(message["content"], f"message:{conversation_id}:{message['seq']}")
        result = await self.db.messages.update_one(
            where, {"$set": {"user_id": user.id, "role": message["role"], "at": message["at"], "body": body,
                             "flag": message.get("flag")}}, upsert=True)
        await self.db.conversations.update_one(
            {"_id": where["conversation_id"], "user_id": user.id},
            {"$set": {"updated_at": message["at"], "reflected": False},
             "$inc": {"messages": 1 if result.upserted_id else 0}})

    async def delete_message(self, user: User, conversation_id: str, seq: int) -> None:
        result = await self.db.messages.delete_one(
            {"conversation_id": ObjectId(conversation_id), "seq": seq, "user_id": user.id})
        if result.deleted_count:
            await self.db.conversations.update_one({"_id": ObjectId(conversation_id)}, {"$inc": {"messages": -1}})

    async def messages(self, user: User, conversation_id: str, start: int = 0) -> list[dict]:
        cursor = self.db.messages.find(
            {"conversation_id": ObjectId(conversation_id), "user_id": user.id, "seq": {"$gte": start}}).sort("seq")
        return [
            {"seq": d["seq"], "role": d["role"], "at": d["at"], "flag": d.get("flag"),
             "content": user.open(d["body"], f"message:{conversation_id}:{d['seq']}")}
            async for d in cursor
        ]

    # ---- memories --------------------------------------------------------

    async def memories(self, user: User) -> list[dict]:
        cursor = self.db.memories.find({"user_id": user.id}).sort("updated_at", DESCENDING).limit(500)
        return [{"id": str(d["_id"]), "at": d["updated_at"], **user.open(d["data"], f"memory:{d['_id']}")}
                async for d in cursor]

    async def save_memory(self, user: User, data: dict, conversation_id: str | None = None, memory_id: str | None = None,
                          at: datetime | None = None) -> None:
        """data is {kind, text, vector}. The vector is encrypted too: it can reveal what the text says."""
        _id = ObjectId(memory_id) if memory_id else ObjectId()
        changes = {"user_id": user.id, "updated_at": at or now(), "data": user.lock(data, f"memory:{_id}")}
        if conversation_id:
            changes["conversation_id"] = ObjectId(conversation_id)
        await self.db.memories.update_one({"_id": _id}, {"$set": changes}, upsert=True)

    async def delete_memory(self, user: User, memory_id: str) -> None:
        if ObjectId.is_valid(memory_id):
            await self.db.memories.delete_one({"_id": ObjectId(memory_id), "user_id": user.id})

    # ---- days ------------------------------------------------------------

    async def day(self, user: User, date: str) -> dict:
        doc = await self.db.days.find_one({"user_id": user.id, "date": date})
        return user.open(doc["data"], f"day:{date}") if doc else {}

    async def save_day(self, user: User, date: str, data: dict) -> None:
        await self.ensure_indexes()
        await self.db.days.update_one(
            {"user_id": user.id, "date": date},
            {"$set": {"data": user.lock(data, f"day:{date}"), "updated_at": now()}}, upsert=True)

    async def days(self, user: User, since: str) -> list[dict]:
        cursor = self.db.days.find({"user_id": user.id, "date": {"$gte": since}}).sort("date")
        return [{"date": d["date"], **user.open(d["data"], f"day:{d['date']}")} async for d in cursor]

    # ---- overall mood ----------------------------------------------------

    async def overview(self, user: User) -> dict:
        doc = await self.db.overviews.find_one({"_id": user.id})
        return user.open(doc["data"], "overview") if doc else {}

    async def save_overview(self, user: User, data: dict) -> None:
        await self.db.overviews.update_one(
            {"_id": user.id}, {"$set": {"user_id": user.id, "data": user.lock(data, "overview")}}, upsert=True)
