"""Reuse the website's real game engines and database through a narrow proxy.

The bot verifies Telegram initData before exchanging an HMAC assertion for a
short-lived site session. Browser cookies are opaque Mini App capabilities;
the site token stays in this process and is never sent back to the browser.
"""
import asyncio
import base64
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
import unicodedata
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web
from yarl import URL

logger = logging.getLogger(__name__)
SITE_ORIGIN = "https://dsipsmule.one"
DEFAULT_SITE = "http://site.dsipsmule.svc.cluster.local"
GAME_MAX_UPLOAD = 25 * 1024 * 1024
MAX_JSON = 24 * 1024
MAX_ASSET_BYTES = 2 * 1024 * 1024
SESSION_LIMIT = 512
SESSION_MAX_AGE = 3600
COOKIE = "__Host-dsip_miniapp_game"
UUID = r"[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}"
ASSETS = frozenset({
    "/ui.js", "/grimoire-game.js", "/grimoire-game.css",
    "/bard-game.js", "/bard-game.css", "/bard-analysis.js", "/bard-analysis-worker.js",
    "/bard-rules.js", "/bard-groove.js", "/signs-game.js", "/signs-game.css",
    "/alchemy-game.js", "/alchemy-game.css",
})
# Only game entry points. No login/admin, activities, user records, URLs,
# arbitrary path forwarding, or open redirects can pass through the proxy.
READS = {
    "/api/games/bard": set(),
    "/api/games/bard/leaderboard": {"trackId", "difficulty", "chartVersion"},
    "/api/games/grimoire": {"mode", "length"},
    "/api/games/grimoire/leaderboard": {"mode", "length", "day"},
    "/api/games/signs": set(),
    "/api/games/alchemy": {"mode"},
    "/api/games/alchemy/leaderboard": {"mode"},
}
WRITES = {
    "/api/games/bard/tracks", "/api/games/bard/runs",
    "/api/games/grimoire/start", "/api/games/grimoire/guess",
    "/api/games/signs/start", "/api/games/signs/round", "/api/games/signs/stop",
    "/api/games/alchemy/start", "/api/games/alchemy/guess",
}
AUDIO = re.compile(rf"^/api/games/bard/tracks/(?:default|{UUID})/audio$")
RECHART = re.compile(rf"^/api/games/bard/tracks/{UUID}/rechart$")
PUBLISH = re.compile(rf"^/api/games/bard/tracks/{UUID}/publish$")
WITHDRAW = re.compile(rf"^/api/games/bard/tracks/{UUID}$")
FINISH = re.compile(rf"^/api/games/bard/runs/{UUID}/finish$")
SAFE_RANGE = re.compile(r"^bytes=(?:\d{0,12}-\d{0,12})$")
TOKEN = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
VERSION = re.compile(r"^[0-9]{1,8}$")


@dataclass
class GameSession:
    user_id: int
    site_token: str
    expires_ms: int


def assertion(secret: str, user: dict, auth_date: int, *, now_ms: int | None = None, max_age: int = SESSION_MAX_AGE):
    """The exact signed, single-use assertion contract with the site backend."""
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    age = min(SESSION_MAX_AGE, max_age)
    expires = min((auth_date + age) * 1000, now_ms + age * 1000)
    if expires <= now_ms or type(user.get("id")) is not int or not 0 < user["id"] < 2**52:
        raise web.HTTPUnauthorized(reason="Сессия Telegram истекла")
    name = " ".join(str(user.get(part, "") or "").strip() for part in ("first_name", "last_name")).strip()
    name = "".join(character for character in name if unicodedata.category(character)[0] != "C").strip()
    name = name.encode("utf-16-le")[:160].decode("utf-16-le", errors="ignore").strip()
    username = str(user.get("username", "") or "")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", username):
        username = ""
    payload = {"v": 1, "id": str(user["id"]), "name": name or "Игрок Telegram", "username": username,
               "issuedAt": now_ms, "expiresAt": expires, "nonce": secrets.token_urlsafe(32)}
    encoded = base64.urlsafe_b64encode(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()).rstrip(b"=").decode("ascii")
    key = hmac.new(secret.encode(), b"dsip-miniapp-session-v1", hashlib.sha256).digest()
    signature = hmac.new(key, encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return encoded, signature, expires


def security_headers():
    return {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": (
            "default-src 'self'; script-src 'self' https://telegram.org; "
            "worker-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' https: blob: data:; media-src 'self' https: blob:; connect-src 'self'; "
            "object-src 'none'; base-uri 'self'; form-action 'self'"
        ),
    }


class GamesBridge:
    def __init__(self):
        self.sessions: OrderedDict[str, GameSession] = OrderedDict()
        self.client: aiohttp.ClientSession | None = None
        # In production the default is the single exact cluster service.
        # A fixed env override is useful only for isolated integration tests.
        self.site = URL(os.getenv("MINI_APP_SITE_URL", DEFAULT_SITE))
        if self.site.scheme not in {"http", "https"} or not self.site.host or self.site.user or self.site.password or self.site.path not in {"", "/"} or self.site.query or self.site.fragment:
            raise ValueError("Некорректный адрес игрового сервиса")
        public = urlsplit(os.getenv("MINI_APP_URL") or "https://bot.dsipsmule.one")
        self.origin = f"{public.scheme}://{public.netloc}"
        self.secure = public.scheme == "https"
        if not self.secure and not (public.scheme == "http" and public.hostname in {"localhost", "127.0.0.1", "::1"}):
            raise ValueError("Мини-приложению нужен HTTPS")
        self.cookie_name = COOKIE if self.secure else "dsip_miniapp_game_local"
        self.upload_slots = asyncio.Semaphore(2)

    async def close(self):
        if self.client:
            await self.client.close()
            self.client = None
        self.sessions.clear()

    def http(self):
        if self.client is None or self.client.closed:
            # DummyCookieJar is essential: the shared upstream client cannot
            # retain one Telegram player's site cookie for another player.
            self.client = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=135, connect=8, sock_read=130),
                cookie_jar=aiohttp.DummyCookieJar(), auto_decompress=False,
                connector=aiohttp.TCPConnector(limit=30, limit_per_host=20),
            )
        return self.client

    @staticmethod
    def key(raw):
        return hashlib.sha256(raw.encode()).hexdigest()

    def prune(self):
        now = int(time.time() * 1000)
        for key, session in list(self.sessions.items()):
            if session.expires_ms <= now:
                self.sessions.pop(key, None)
        while len(self.sessions) >= SESSION_LIMIT:
            self.sessions.popitem(last=False)

    def find(self, request):
        raw = request.cookies.get(self.cookie_name, "")
        if not TOKEN.fullmatch(raw):
            return None
        key = self.key(raw)
        session = self.sessions.get(key)
        if session and session.expires_ms > int(time.time() * 1000):
            self.sessions.move_to_end(key)
            return session
        if session:
            self.sessions.pop(key, None)
        return None

    def authenticate(self, request):
        session = self.find(request)
        if not session:
            raise web.HTTPUnauthorized(reason="Откройте игры из мини-приложения Telegram")
        return session

    def same_origin(self, request):
        # Site receives only same-origin bot mutations, with an independently
        # authenticated cookie. Neither a forged Telegram ID nor foreign Origin suffices.
        if request.headers.get("Origin") != self.origin:
            raise web.HTTPForbidden(reason="Недопустимый адрес запроса")

    async def establish(self, request):
        self.same_origin(request)
        user, auth_date = request["user"], request["telegram_auth_date"]
        existing = self.find(request)
        if existing and existing.user_id == user["id"] and existing.expires_ms > int(time.time() * 1000) + 15000:
            return web.json_response({"ready": True, "expiresAt": existing.expires_ms})
        if existing:
            self.sessions.pop(self.key(request.cookies[self.cookie_name]), None)
        secret = os.getenv("ACTIVITIES_SECRET", "")
        if not secret:
            raise web.HTTPServiceUnavailable(reason="Игровой сервис пока не настроен")
        encoded, signature, expiry = assertion(secret, user, auth_date, max_age=int(os.getenv("MINI_APP_AUTH_MAX_AGE", "3600")))
        headers = {"Origin": SITE_ORIGIN, "X-Miniapp-Assertion": encoded, "X-Miniapp-Signature": signature,
                   "Accept-Encoding": "identity"}
        try:
            async with self.http().post(self.site.with_path("/auth/miniapp/session"), headers=headers, json={}, allow_redirects=False) as response:
                if response.status != 201:
                    # Do not return upstream auth payloads or exception strings to the client.
                    logger.warning("Site game session exchange failed (HTTP %s)", response.status)
                    raise web.HTTPBadGateway(reason="Игровой сервис недоступен. Попробуйте ещё раз")
                body = bytearray()
                async for chunk in response.content.iter_chunked(1024):
                    body.extend(chunk)
                    if len(body)>4096:
                        raise ValueError("oversized session response")
                info = json.loads(body)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, TypeError):
            logger.warning("Site game session exchange unavailable")
            raise web.HTTPBadGateway(reason="Игровой сервис не ответил") from None
        if not isinstance(info, dict):
            raise web.HTTPBadGateway(reason="Не удалось подтвердить игровую сессию")
        token, expires = info.get("sessionToken"), info.get("expiresAt")
        if not isinstance(token, str) or not TOKEN.fullmatch(token) or type(expires) is not int or not int(time.time() * 1000) < expires <= expiry:
            raise web.HTTPBadGateway(reason="Не удалось подтвердить игровую сессию")
        self.prune()
        cookie = secrets.token_urlsafe(32)
        self.sessions[self.key(cookie)] = GameSession(user["id"], token, expires)
        result = web.json_response({"ready": True, "expiresAt": expires})
        result.set_cookie(self.cookie_name, cookie, max_age=max(1, (expires - int(time.time() * 1000)) // 1000),
                          secure=self.secure, httponly=True, samesite="Strict", path="/")
        return result

    def allowed(self, request):
        path, method = request.path, request.method
        if path in ASSETS and method in {"GET", "HEAD"}:
            query_allowed = {"v"}
            kind = "asset"
        elif path in READS and method == "GET":
            query_allowed = READS[path]
            kind = "json"
        elif AUDIO.fullmatch(path) and method in {"GET", "HEAD"}:
            query_allowed = set()
            kind = "audio"
        elif method == "POST" and (path in WRITES or RECHART.fullmatch(path) or FINISH.fullmatch(path) or PUBLISH.fullmatch(path)):
            query_allowed = set()
            kind = "upload" if path == "/api/games/bard/tracks" else "rechart" if RECHART.fullmatch(path) else "json"
        elif method == "DELETE" and WITHDRAW.fullmatch(path):
            query_allowed = set()
            kind = "json"
        else:
            raise web.HTTPNotFound()
        query = list(request.rel_url.query.items())
        if len(request.query_string) > 512 or len(query) > 4 or len({key for key, _ in query}) != len(query):
            raise web.HTTPBadRequest(reason="Некорректные параметры")
        if any(key not in query_allowed or len(value) > 200 for key, value in query):
            raise web.HTTPBadRequest(reason="Некорректные параметры")
        if path == "/api/games/alchemy" and any(value not in {"daily", "practice"} for key, value in query if key == "mode"):
            raise web.HTTPBadRequest(reason="Некорректный режим Алхимии")
        if path == "/api/games/alchemy/leaderboard" and any(value != "daily" for key, value in query if key == "mode"):
            raise web.HTTPBadRequest(reason="Рейтинг доступен только для рецепта дня")
        if kind == "asset" and any(not VERSION.fullmatch(value) for _, value in query):
            raise web.HTTPBadRequest(reason="Некорректная версия")
        return kind, query

    @staticmethod
    async def read_body(request, limit):
        parts, size = [], 0
        async for chunk in request.content.iter_chunked(65536):
            size += len(chunk)
            if size > limit:
                raise web.HTTPRequestEntityTooLarge(max_size=limit, actual_size=size)
            parts.append(chunk)
        return b"".join(parts)

    async def proxy(self, request):
        kind, query = self.allowed(request)
        session = self.authenticate(request)
        headers = {"Cookie": "dsip_session=" + session.site_token, "Accept-Encoding": "identity"}
        body = None
        if request.method == "POST":
            self.same_origin(request)
            headers["Origin"] = SITE_ORIGIN
            limit = GAME_MAX_UPLOAD if kind == "upload" else 300 * 1024 if kind == "rechart" else MAX_JSON
            mime = "multipart/form-data" if kind in {"upload", "rechart"} else "application/json"
            if request.content_type != mime or len(request.headers.get("Content-Type", "")) > 512:
                raise web.HTTPUnsupportedMediaType(reason="Неверный формат данных")
            if request.content_length is not None and request.content_length > limit:
                raise web.HTTPRequestEntityTooLarge(max_size=limit, actual_size=request.content_length)
            headers["Content-Type"] = request.headers["Content-Type"]
            if kind == "upload":
                # Bound two large in-flight uploads; bot's other commands never
                # wait behind a wave of game audio buffers.
                async with self.upload_slots:
                    body = await self.read_body(request, limit)
                    return await self.forward(request, query, kind, headers, body)
            body = await self.read_body(request, limit)
        elif request.method == "DELETE":
            self.same_origin(request)
            headers["Origin"] = SITE_ORIGIN
            if request.can_read_body:
                body = await self.read_body(request, MAX_JSON)
                if body:
                    if request.content_type != "application/json":
                        raise web.HTTPUnsupportedMediaType(reason="Неверный формат данных")
                    headers["Content-Type"] = request.headers["Content-Type"]
        elif kind == "audio" and request.headers.get("Range"):
            value = request.headers["Range"]
            if not SAFE_RANGE.fullmatch(value):
                raise web.HTTPBadRequest(reason="Некорректный диапазон аудио")
            headers["Range"] = value
        return await self.forward(request, query, kind, headers, body)

    async def forward(self, request, query, kind, headers, body):
        url = self.site.with_path(request.path).with_query(query)
        try:
            async with self.http().request(request.method, url, headers=headers, data=body, allow_redirects=False) as upstream:
                if 300 <= upstream.status < 400:
                    raise web.HTTPBadGateway(reason="Игровой сервис перенаправил запрос")
                # Never forward Set-Cookie, Location, authorization or arbitrary
                # upstream security/config headers. Every response is no-store.
                out_headers = security_headers()
                for name in ("Content-Type", "Content-Range", "Accept-Ranges"):
                    if upstream.headers.get(name):
                        out_headers[name] = upstream.headers[name]
                if kind == "audio" and upstream.status in {200, 206}:
                    size = upstream.content_length
                    if size is not None and size > GAME_MAX_UPLOAD:
                        raise web.HTTPBadGateway(reason="Аудиофайл слишком большой")
                    if size is not None:
                        out_headers["Content-Length"] = str(size)
                    response = web.StreamResponse(status=upstream.status, headers=out_headers)
                    await response.prepare(request)
                    if request.method != "HEAD":
                        transferred = 0
                        async for chunk in upstream.content.iter_chunked(65536):
                            transferred += len(chunk)
                            if transferred > GAME_MAX_UPLOAD:
                                response.force_close()
                                break
                            await response.write(chunk)
                    await response.write_eof()
                    return response
                if upstream.content_length is not None and upstream.content_length > MAX_ASSET_BYTES:
                    raise web.HTTPBadGateway(reason="Ответ игрового сервиса слишком большой")
                # Read bounded, including when the upstream has no Content-Length.
                parts, total = [], 0
                async for chunk in upstream.content.iter_chunked(65536):
                    total += len(chunk)
                    if total > MAX_ASSET_BYTES:
                        raise web.HTTPBadGateway(reason="Ответ игрового сервиса слишком большой")
                    parts.append(chunk)
                return web.Response(status=upstream.status, body=b"".join(parts), headers=out_headers)
        except (aiohttp.ClientError, asyncio.TimeoutError):
            logger.warning("Game proxy upstream unavailable")
            raise web.HTTPBadGateway(reason="Игровой сервис не ответил. Попробуйте ещё раз") from None
