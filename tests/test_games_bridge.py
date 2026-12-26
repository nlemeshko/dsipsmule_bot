"""The Telegram game bridge never forwards a browser-supplied identity/token."""
import base64
import hashlib
import hmac
import json
import os
import time
import unittest
from collections import defaultdict
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp import web, FormData
from aiohttp.test_utils import TestClient, TestServer
from miniapp.server import MiniAppServer
from miniapp.games import COOKIE, assertion
from test_miniapp import TOKEN, signed

SECRET = "test-only-shared-secret"
ORIGIN = "https://bot.dsipsmule.one"


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.seen = []
        self.exchange = []
        self.tokens = {}
        self.nonces = set()
        upstream = web.Application(client_max_size=26*1024*1024)
        upstream.router.add_post("/auth/miniapp/session", self.issue)
        upstream.router.add_route("*", "/{tail:.*}", self.game)
        self.upstream = TestServer(upstream)
        await self.upstream.start_server()
        self.addAsyncCleanup(self.upstream.close)
        self.env = patch.dict(os.environ, {"MINI_APP_URL": ORIGIN, "MINI_APP_SITE_URL": str(self.upstream.make_url("/")), "ACTIVITIES_SECRET": SECRET})
        self.env.start()
        self.addCleanup(self.env.stop)
        bot = SimpleNamespace(send_message=AsyncMock(), send_photo=AsyncMock(), send_voice=AsyncMock(), send_audio=AsyncMock(), get_file=AsyncMock(), username="testbot")
        self.server = MiniAppServer(SimpleNamespace(bot=bot, user_data=defaultdict(dict), bot_data={}), TOKEN)
        self.client = TestClient(TestServer(self.server.app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def issue(self, request):
        self.assertEqual(request.headers["Origin"], "https://dsipsmule.one")
        self.assertNotIn("X-Telegram-Init-Data", request.headers)
        encoded = request.headers["X-Miniapp-Assertion"]
        key = hmac.new(SECRET.encode(), b"dsip-miniapp-session-v1", hashlib.sha256).digest()
        expected = hmac.new(key, encoded.encode(), hashlib.sha256).hexdigest()
        self.assertTrue(hmac.compare_digest(expected, request.headers["X-Miniapp-Signature"]))
        payload = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        self.assertEqual(set(payload), {"v", "id", "name", "username", "issuedAt", "expiresAt", "nonce"})
        self.assertNotIn(payload["nonce"], self.nonces)
        self.nonces.add(payload["nonce"])
        self.assertEqual(payload["v"], 1)
        self.assertGreater(payload["expiresAt"], payload["issuedAt"])
        self.assertLessEqual(payload["expiresAt"] - payload["issuedAt"], 3600000)
        token = hashlib.sha256(payload["nonce"].encode()).hexdigest()
        self.tokens[token] = payload["id"]
        self.exchange.append(payload)
        return web.json_response({"sessionToken": token, "expiresAt": payload["expiresAt"]}, status=201,
                                 headers={"Set-Cookie": "upstream-secret=must-not-leak"})

    async def game(self, request):
        token = request.cookies.get("dsip_session")
        user = self.tokens.get(token)
        if not user:
            return web.json_response({"error": "no session"}, status=401)
        record = {"path": request.path, "method": request.method, "user": user, "origin": request.headers.get("Origin"), "range": request.headers.get("Range"), "cookie": request.cookies, "query": dict(request.query)}
        self.assertNotIn("X-Telegram-Init-Data", request.headers)
        self.assertNotIn("X-Miniapp-Assertion", request.headers)
        self.assertEqual(set(request.cookies), {"dsip_session"})
        if request.method in {"POST", "DELETE"}:
            self.assertEqual(record["origin"], "https://dsipsmule.one")
            record["body"] = await request.read()
        self.seen.append(record)
        if request.path.endswith("/audio"):
            return web.Response(status=206, body=b"synthetic-test-audio", headers={"Content-Type": "audio/wav", "Content-Range": "bytes 0-19/100", "Accept-Ranges": "bytes"})
        if request.path.endswith(".js"):
            return web.Response(text="export const test = true;", content_type="application/javascript", headers={"Set-Cookie": "site=never-forward"})
        if request.path.endswith(".css"):
            return web.Response(text=".grimoire-keys { display: flex; }", content_type="text/css", headers={"Set-Cookie": "site=never-forward"})
        return web.json_response({"user": user, "ok": True}, headers={"Set-Cookie": "site=never-forward", "Location": "https://example.invalid"})

    async def start(self, user=101, *, cookie=None, origin=ORIGIN, raw=None):
        headers = {"Origin": origin, "X-Telegram-Init-Data": raw if raw is not None else signed(user)}
        if cookie:
            headers["Cookie"] = f"{COOKIE}={cookie}"
        return await self.client.post("/api/game-session", json={}, headers=headers)

    async def test_exchange_verified_identity_cookie_expiry_and_account_isolation(self):
        self.assertEqual((await self.client.post("/api/game-session", json={})).status, 401)
        self.assertEqual((await self.start(origin="https://other.example")).status, 403)
        self.assertEqual((await self.start(raw=signed().replace("tester", "attacker"))).status, 401)
        self.assertEqual((await self.start(raw=signed(auth_date="1"))).status, 401)
        self.assertEqual(len(self.exchange), 0)
        first = await self.start()
        self.assertEqual(first.status, 200, await first.text())
        result = await first.json()
        self.assertEqual(set(result), {"ready", "expiresAt"})
        self.assertTrue(result["ready"])
        stored = first.cookies[COOKIE]
        self.assertTrue(stored["secure"])
        self.assertTrue(stored["httponly"])
        self.assertEqual(stored["samesite"], "Strict")
        self.assertEqual(stored["path"], "/")
        self.assertEqual(set(first.cookies), {COOKIE})
        cookie = stored.value
        self.assertNotIn(cookie, json.dumps(result))
        self.assertEqual(self.exchange[0]["id"], "101")
        self.assertEqual(self.exchange[0]["username"], "tester")
        self.assertEqual(self.exchange[0]["name"], "Тест")
        reused = await self.start(cookie=cookie)
        self.assertEqual(reused.status, 200)
        self.assertEqual(len(self.exchange), 1)
        first_game = await self.client.get("/api/games/bard", headers={"Cookie": f"{COOKIE}={cookie}"})
        self.assertEqual((await first_game.json())["user"], "101")
        second = await self.start(202, cookie=cookie)
        self.assertEqual(second.status, 200)
        cookie2 = second.cookies[COOKIE].value
        self.assertNotEqual(cookie, cookie2)
        self.assertEqual(self.exchange[1]["id"], "202")
        gone = await self.client.get("/api/games/bard", headers={"Cookie": f"{COOKIE}={cookie}"})
        self.assertEqual(gone.status, 401)
        second_game = await self.client.get("/api/games/bard", headers={"Cookie": f"{COOKIE}={cookie2}"})
        self.assertEqual((await second_game.json())["user"], "202")
        self.server.games.sessions[self.server.games.key(cookie2)].expires_ms = int(time.time() * 1000) - 1
        self.assertEqual((await self.client.get("/api/games/bard", headers={"Cookie": f"{COOKIE}={cookie2}"})).status, 401)

    async def test_strict_proxy_methods_paths_headers_range_and_upload(self):
        for path in ("/api/games/bard","/signs-game.js?v=1","/ui.js?v=3","/grimoire-game.js?v=3","/grimoire-game.css?v=5",
            "/api/games/alchemy?mode=practice","/alchemy-game.js?v=3","/alchemy-game.css?v=2",
            "/bard-game.js?v=9","/bard-game.css?v=8"):
            self.assertEqual((await self.client.get(path)).status, 401)
        start = await self.start()
        cookie = start.cookies[COOKIE].value
        headers = {"Cookie": f"{COOKIE}={cookie}", "Origin": ORIGIN, "X-Telegram-Init-Data": "FORGED", "X-Site-Token": "FORGED"}
        for path in ("/api/games/bard","/api/games/grimoire?mode=daily&length=5","/api/games/signs","/api/games/alchemy","/api/games/alchemy/leaderboard"):
            response = await self.client.get(path, headers=headers)
            self.assertEqual(response.status, 200, await response.text())
            self.assertEqual((await response.json())["user"], "101")
            self.assertNotIn("Set-Cookie", response.headers)
            self.assertNotIn("Location", response.headers)
            self.assertIn("no-store", response.headers["Cache-Control"])
        for mode in ("daily", "practice"):
            response = await self.client.get(f"/api/games/alchemy?mode={mode}", headers=headers)
            self.assertEqual(response.status, 200)
            self.assertEqual(self.seen[-1]["query"], {"mode": mode})
            self.assertIn("no-store", response.headers["Cache-Control"])
        daily_board = await self.client.get("/api/games/alchemy/leaderboard?mode=daily", headers=headers)
        self.assertEqual(daily_board.status, 200)
        self.assertEqual(self.seen[-1]["query"], {"mode": "daily"})
        for path, version, content_type in (("/signs-game.js?v=1","1","application/javascript"),
            ("/grimoire-game.js?v=3","3","application/javascript"),
            ("/grimoire-game.css?v=5","5","text/css"),
            ("/alchemy-game.js?v=3","3","application/javascript"),
            ("/alchemy-game.css?v=2","2","text/css"),
            ("/bard-game.js?v=9","9","application/javascript"),
            ("/bard-game.css?v=8","8","text/css")):
            asset = await self.client.get(path, headers=headers)
            self.assertEqual(asset.status, 200)
            self.assertIn(content_type, asset.headers["Content-Type"])
            self.assertNotIn("Set-Cookie", asset.headers)
            self.assertIn("no-store", asset.headers["Cache-Control"])
            self.assertEqual(self.seen[-1]["query"], {"v":version})
        before = len(self.seen)
        for path in ("/api/games/admin","/api/games/bard/whatever","/api/games/../../api/admin","/api/games/bard?url=https://example.invalid","/grimoire-game.js?v=evil",
            "/api/games/alchemy?mode=other","/api/games/alchemy?mode=practice&mode=daily",
            "/api/games/alchemy?mode=practice&answer=spoiler","/api/games/alchemy/anything",
            "/api/games/alchemy/leaderboard?mode=practice","/api/games/alchemy/leaderboard?mode=daily&answer=spoiler"):
            response = await self.client.get(path, headers=headers)
            self.assertIn(response.status, {400, 401, 404})
        self.assertEqual(len(self.seen), before)
        write = await self.client.post("/api/games/grimoire/start", json={"length":5,"mode":"practice"}, headers=headers)
        self.assertEqual(write.status, 200)
        self.assertEqual(json.loads(self.seen[-1]["body"]), {"length":5,"mode":"practice"})
        for endpoint, body in (("start", {"mode":"practice","fresh":True}),
            ("start", {"mode":"practice","fresh":True,"abandon":True,"previousId":"11111111-2222-3333-4444-555555555555"}),
            ("guess", {"mode":"practice","id":"11111111-2222-3333-4444-555555555555","attempt":1,"ids":["a","b","c","d"]})):
            response = await self.client.post(f"/api/games/alchemy/{endpoint}", json=body, headers=headers)
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(self.seen[-1]["body"]), body)
            self.assertIn("no-store", response.headers["Cache-Control"])
        cors = await self.client.post("/api/games/grimoire/start", json={}, headers={**headers,"Origin":"https://evil.example"})
        self.assertEqual(cors.status, 403)
        self.assertEqual((await self.client.post("/api/games/signs/start", data="text", headers=headers)).status, 415)
        self.assertEqual((await self.client.post("/api/games/signs/start", json={"x":"x"*25000}, headers=headers)).status, 413)
        uuid = "11111111-2222-3333-4444-555555555555"
        upload = FormData()
        upload.add_field("share", "true")
        upload.add_field("audio", b"synthetic-audio", filename="fixture.wav", content_type="audio/wav")
        uploaded = await self.client.post("/api/games/bard/tracks", data=upload, headers=headers)
        self.assertEqual(uploaded.status, 200)
        self.assertIn(b"synthetic-audio", self.seen[-1]["body"])
        self.assertEqual((await self.client.post(f"/api/games/bard/tracks/{uuid}/publish", json={"share":True}, headers=headers)).status, 200)
        self.assertEqual((await self.client.delete(f"/api/games/bard/tracks/{uuid}", headers=headers)).status, 200)
        self.assertEqual((await self.client.delete("/api/games/bard/tracks/default", headers=headers)).status, 404)
        audio = await self.client.get(f"/api/games/bard/tracks/{uuid}/audio", headers={**headers,"Range":"bytes=0-19"})
        self.assertEqual(audio.status, 206)
        self.assertEqual(await audio.read(), b"synthetic-test-audio")
        self.assertEqual(audio.headers["Content-Range"], "bytes 0-19/100")
        self.assertEqual(self.seen[-1]["range"], "bytes=0-19")
        self.assertIn("no-store", audio.headers["Cache-Control"])
        self.assertEqual((await self.client.get(f"/api/games/bard/tracks/{uuid}/audio", headers={**headers,"Range":"bytes=0-1,4-8"})).status, 400)

    def test_assertion_respects_original_auth_age(self):
        now = int(time.time()*1000)
        user = {"id": 773, "first_name":"Test", "last_name":"User"}
        encoded, signature, expires = assertion(SECRET,user,now//1000-3590,now_ms=now)
        self.assertLessEqual(expires-now,10000)
        self.assertEqual(len(signature),64)
        payload=json.loads(base64.urlsafe_b64decode(encoded+"="*(-len(encoded)%4)))
        self.assertEqual(payload["id"],"773")
        self.assertEqual(payload["username"], "")
        encoded, _, _ = assertion(SECRET, dict(user, username="player_773"), now//1000, now_ms=now)
        payload = json.loads(base64.urlsafe_b64decode(encoded+"="*(-len(encoded)%4)))
        self.assertEqual(payload["username"], "player_773")
        with self.assertRaises(web.HTTPUnauthorized):
            assertion(SECRET,user,now//1000-3601,now_ms=now)
