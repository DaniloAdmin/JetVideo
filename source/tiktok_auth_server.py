import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import threading
import time
from dataclasses import dataclass, field
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from tiktok_auth import (
    BODY_LIMIT,
    DEFAULT_REDIRECT_PORT,
    LOOPBACK_HOST,
    PUBLISH_SCOPE,
    NoRedirect,
    redirect_uri,
    valid_access_key,
)


TOKEN_URL = 'https://open.tiktokapis.com/v2/oauth/token/'
REVOKE_URL = 'https://open.tiktokapis.com/v2/oauth/revoke/'
MAX_SESSIONS = 32


class AuthRequestError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class Tokens:
    access: str = field(repr=False)
    refresh: str = field(repr=False)
    expires_at: int
    refresh_expires_at: int
    open_id: str = field(repr=False)

    @classmethod
    def from_tiktok(cls, payload):
        now = int(time.time())
        try:
            access = payload['access_token']
            refresh = payload['refresh_token']
            open_id = payload['open_id']
            expires = int(payload['expires_in'])
            refresh_expires = int(payload['refresh_expires_in'])
            if not all(isinstance(value, str) and value for value in (access, refresh, open_id)):
                raise ValueError
            if min(expires, refresh_expires) <= 0:
                raise ValueError
            scopes = {scope.strip() for scope in payload['scope'].split(',')}
        except (AttributeError, KeyError, ValueError, TypeError, OverflowError):
            raise AuthRequestError(502, 'invalid_tiktok_response') from None
        if PUBLISH_SCOPE not in scopes:
            raise AuthRequestError(403, 'scope_not_granted')
        return cls(access, refresh, now + expires, now + refresh_expires, open_id)

    def client_payload(self, session_token):
        return {
            'access_token': self.access,
            'session_token': session_token,
            'expires_at': self.expires_at,
            'open_id': self.open_id,
            'scopes': [PUBLISH_SCOPE],
        }


class TikTokAuthBroker:
    def __init__(self, client_key, client_secret, access_key, redirect_port):
        self.client_key = client_key
        self.client_secret = client_secret
        self.access_key = access_key
        self.redirect_uri = redirect_uri(redirect_port)
        self.opener = build_opener(NoRedirect())
        self.sessions = {}
        self.lock = threading.Lock()

    def authorized(self, header):
        expected = f'Bearer {self.access_key}'.encode('ascii')
        return hmac.compare_digest(header.encode('utf-8'), expected)

    def exchange(self, body):
        code = body.get('code', '')
        verifier = body.get('code_verifier', '')
        if (
            not isinstance(code, str) or not 0 < len(code) <= 4096
            or not isinstance(verifier, str) or not re.fullmatch(r'[A-Za-z0-9_.~-]{43,128}', verifier)
            or body.get('redirect_uri') != self.redirect_uri
        ):
            raise AuthRequestError(400, 'invalid_request')

        with self.lock:
            self._discard_expired_sessions()
            if len(self.sessions) >= MAX_SESSIONS:
                raise AuthRequestError(429, 'session_limit')
            tokens = Tokens.from_tiktok(self._request_tiktok(TOKEN_URL, {
                'grant_type': 'authorization_code',
                'code': code,
                'code_verifier': verifier,
                'redirect_uri': self.redirect_uri,
            }))
            previous = [key for key, value in self.sessions.items() if value.open_id == tokens.open_id]
            for key in previous:
                del self.sessions[key]
            session_token = secrets.token_urlsafe(32)
            self.sessions[self._session_digest(session_token)] = tokens
            return tokens.client_payload(session_token)

    def refresh(self, body):
        session_token, digest = self._session_key(body)
        with self.lock:
            tokens = self._current_session(digest)
            if tokens.expires_at <= time.time() + 120:
                tokens = self._rotate(digest, tokens)
            return tokens.client_payload(session_token)

    def disconnect(self, body):
        _, digest = self._session_key(body)
        with self.lock:
            tokens = self._current_session(digest)
            if tokens.expires_at <= time.time():
                tokens = self._rotate(digest, tokens)
            self._request_tiktok(REVOKE_URL, {'token': tokens.access})
            del self.sessions[digest]
        return {}

    @staticmethod
    def _session_digest(session_token):
        return hashlib.sha256(session_token.encode('ascii')).digest()

    def _session_key(self, body):
        token = body.get('session_token')
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
            raise AuthRequestError(400, 'invalid_request')
        return token, self._session_digest(token)

    def _discard_expired_sessions(self):
        now = time.time()
        expired = [digest for digest, tokens in self.sessions.items() if tokens.refresh_expires_at <= now]
        for digest in expired:
            del self.sessions[digest]

    def _current_session(self, digest):
        self._discard_expired_sessions()
        tokens = self.sessions.get(digest)
        if tokens is None:
            raise AuthRequestError(404, 'session_expired')
        return tokens

    def _rotate(self, digest, previous):
        try:
            tokens = Tokens.from_tiktok(self._request_tiktok(TOKEN_URL, {
                'grant_type': 'refresh_token', 'refresh_token': previous.refresh,
            }))
        except AuthRequestError as error:
            if error.code in ('tiktok_rejected', 'scope_not_granted'):
                self.sessions.pop(digest, None)
                raise AuthRequestError(404, 'session_expired') from None
            raise
        if tokens.open_id != previous.open_id:
            self.sessions.pop(digest, None)
            raise AuthRequestError(502, 'invalid_tiktok_response')
        self.sessions[digest] = tokens
        return tokens

    def _request_tiktok(self, url, body):
        form = {'client_key': self.client_key, 'client_secret': self.client_secret, **body}
        request = Request(
            url, data=urlencode(form).encode('utf-8'), method='POST', headers={
                'Content-Type': 'application/x-www-form-urlencoded',
                'Cache-Control': 'no-cache',
                'Accept': 'application/json',
            },
        )
        try:
            with self.opener.open(request, timeout=15) as response:
                raw = response.read(BODY_LIMIT + 1)
                payload = json.loads(raw) if raw else {}
        except HTTPError as error:
            status = error.code
            error.close()
            if status in (400, 401, 403):
                raise AuthRequestError(422, 'tiktok_rejected') from None
            raise AuthRequestError(502, 'tiktok_unavailable') from None
        except (URLError, OSError, ValueError, HTTPException):
            raise AuthRequestError(502, 'tiktok_unavailable') from None
        if len(raw) > BODY_LIMIT or not isinstance(payload, dict):
            raise AuthRequestError(502, 'invalid_tiktok_response')
        if payload.get('error'):
            code = payload['error']
            if code in ('invalid_request', 'invalid_grant', 'invalid_client', 'access_denied', 'unauthorized_client'):
                raise AuthRequestError(422, 'tiktok_rejected')
            raise AuthRequestError(502, 'tiktok_unavailable')
        return payload


def broker_handler(broker):
    routes = {
        '/v1/tiktok/exchange': broker.exchange,
        '/v1/tiktok/refresh': broker.refresh,
        '/v1/tiktok/disconnect': broker.disconnect,
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                operation = routes.get(self.path)
                if operation is None:
                    raise AuthRequestError(404, 'unknown_endpoint')
                if len(self.headers.get_all('Authorization', [])) != 1 or not broker.authorized(
                    self.headers['Authorization'],
                ):
                    raise AuthRequestError(401, 'invalid_access_key')
                payload = operation(self._request_body())
            except AuthRequestError as error:
                self._respond(error.status, {'error': error.code})
                return
            self._respond(200, payload)

        def _request_body(self):
            lengths = self.headers.get_all('Content-Length', [])
            if (
                len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,5}', lengths[0])
                or self.headers.get('Transfer-Encoding') is not None
                or self.headers.get_content_type() != 'application/json'
            ):
                raise AuthRequestError(400, 'invalid_request')
            size = int(lengths[0])
            if not 0 < size <= BODY_LIMIT:
                raise AuthRequestError(400, 'invalid_request')
            try:
                raw = self.rfile.read(size)
                payload = json.loads(raw)
            except (OSError, ValueError, RecursionError):
                raise AuthRequestError(400, 'invalid_request') from None
            if len(raw) != size or not isinstance(payload, dict):
                raise AuthRequestError(400, 'invalid_request')
            return payload

        def _respond(self, status, payload):
            body = json.dumps(payload).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)

    return Handler


class BrokerServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        exclusive = getattr(socket, 'SO_EXCLUSIVEADDRUSE', None)
        if exclusive is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(10)
        return connection, address

    def handle_error(self, request, client_address):
        pass


def main():
    parser = argparse.ArgumentParser(description='JetVideo TikTok sandbox authorization server.')
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--redirect-port', type=int, default=DEFAULT_REDIRECT_PORT)
    args = parser.parse_args()
    if not all(1024 <= port <= 65535 for port in (args.port, args.redirect_port)) or args.port == args.redirect_port:
        parser.error('Choose different ports from 1024 to 65535 for the server and desktop callback.')
    client_key = os.environ.get('TIKTOK_CLIENT_KEY', '').strip()
    client_secret = os.environ.get('TIKTOK_CLIENT_SECRET', '').strip()
    access_key = os.environ.get('JETVIDEO_TIKTOK_BACKEND_ACCESS_KEY', '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', client_key) or not client_secret:
        parser.error('Set TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET in the server process environment.')
    if not valid_access_key(access_key):
        parser.error('Set JETVIDEO_TIKTOK_BACKEND_ACCESS_KEY to a random URL-safe value of at least 32 characters.')
    broker = TikTokAuthBroker(client_key, client_secret, access_key, args.redirect_port)
    try:
        with BrokerServer((LOOPBACK_HOST, args.port), broker_handler(broker)) as server:
            print(f'TikTok sandbox authorization server is listening on http://{LOOPBACK_HOST}:{args.port}', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return
    except OSError:
        parser.exit(1, 'Could not start the authorization server on the requested local port.\n')


if __name__ == '__main__':
    main()
