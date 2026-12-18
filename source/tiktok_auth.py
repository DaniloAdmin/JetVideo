import hashlib
import hmac
import json
import re
import secrets
import socket
import time
import webbrowser
from dataclasses import dataclass, field
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


LOOPBACK_HOST = '127.0.0.1'
CALLBACK_PATH = '/tiktok/callback'
AUTHORIZATION_URL = 'https://www.tiktok.com/v2/auth/authorize/'
PUBLISH_SCOPE = 'video.publish'
DEFAULT_REDIRECT_PORT = 8765
BODY_LIMIT = 32 * 1024


class TikTokAuthError(RuntimeError):
    pass


@dataclass(frozen=True)
class TikTokSession:
    access_token: str = field(repr=False)
    expires_at: int
    session_token: str = field(repr=False)
    open_id: str = field(repr=False)
    scopes: tuple[str, ...]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def redirect_uri(port):
    return f'http://{LOOPBACK_HOST}:{port}{CALLBACK_PATH}'


def valid_access_key(value):
    return re.fullmatch(r'[A-Za-z0-9_-]{32,256}', value) is not None


def backend_origin(value):
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise TikTokAuthError('Invalid TikTok authorization server address.') from None

    valid_scheme = parts.scheme == 'https' or (
        parts.scheme == 'http' and parts.hostname == LOOPBACK_HOST
    )
    if (
        not valid_scheme or not parts.hostname or parts.username is not None
        or parts.path not in ('', '/') or parts.query or parts.fragment or port == 0
    ):
        raise TikTokAuthError('Use an HTTPS authorization server or http://127.0.0.1 for local testing.')
    return value.rstrip('/')


class CallbackServer(HTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        exclusive = getattr(socket, 'SO_EXCLUSIVEADDRUSE', None)
        if exclusive is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(2)
        return connection, address

    def handle_error(self, request, client_address):
        pass


def callback_handler(expected_state, expected_host, result):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            parts = urlsplit(self.path)
            if self.headers.get('Host') != expected_host or parts.path != CALLBACK_PATH:
                self._respond(404, 'Callback not found.')
                return

            try:
                query = parse_qs(parts.query, max_num_fields=12)
            except ValueError:
                self._respond(400, 'Invalid callback.')
                return
            state = query.get('state', [])
            if len(state) != 1 or not hmac.compare_digest(state[0].encode(), expected_state.encode()):
                self._respond(400, 'Invalid callback state.')
                return

            code = query.get('code', [])
            if 'error' in query or len(code) != 1 or not code[0]:
                result['error'] = True
                self._respond(400, 'TikTok authorization was not completed. Return to JetVideo.')
                return

            result['code'] = code[0]
            self._respond(200, 'Authorization received. You can close this tab and return to JetVideo.')

        def _respond(self, status, message):
            body = message.encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)

    return Handler


class TikTokDesktopAuth:
    def __init__(self, backend_url, client_key, backend_access_key, redirect_port=DEFAULT_REDIRECT_PORT):
        self.backend_url = backend_origin(backend_url)
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', client_key):
            raise TikTokAuthError('Enter the TikTok Client key from the Developer Portal.')
        if not valid_access_key(backend_access_key):
            raise TikTokAuthError('Enter the authorization server access key supplied by its operator.')
        if type(redirect_port) is not int or not 1024 <= redirect_port <= 65535:
            raise TikTokAuthError('Choose a callback port from 1024 to 65535.')
        self.client_key = client_key
        self.backend_access_key = backend_access_key
        self.redirect_port = redirect_port
        handlers = [NoRedirect()]
        if urlsplit(self.backend_url).hostname == LOOPBACK_HOST:
            handlers.append(ProxyHandler({}))
        self.opener = build_opener(*handlers)

    def connect(self, timeout=180):
        result = {}
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        target = redirect_uri(self.redirect_port)
        parameters = {
            'client_key': self.client_key,
            'scope': PUBLISH_SCOPE,
            'redirect_uri': target,
            'state': state,
            'response_type': 'code',
            'code_challenge': hashlib.sha256(verifier.encode('ascii')).hexdigest(),
            'code_challenge_method': 'S256',
        }
        expected_host = f'{LOOPBACK_HOST}:{self.redirect_port}'
        try:
            server = CallbackServer((LOOPBACK_HOST, self.redirect_port), callback_handler(state, expected_host, result))
        except OSError:
            raise TikTokAuthError(f'Cannot listen on the TikTok callback port {self.redirect_port}.') from None

        with server:
            server.timeout = 0.5
            try:
                opened = webbrowser.open_new_tab(f'{AUTHORIZATION_URL}?{urlencode(parameters)}')
            except (OSError, webbrowser.Error):
                opened = False
            if not opened:
                raise TikTokAuthError('Could not open the browser for TikTok authorization.')
            deadline = time.monotonic() + timeout
            while not result and time.monotonic() < deadline:
                server.handle_request()

        if 'error' in result:
            raise TikTokAuthError('TikTok authorization was declined or failed.')
        if 'code' not in result:
            raise TikTokAuthError('Timed out waiting for TikTok authorization.')
        return self._session(self._request('exchange', {
            'code': result['code'], 'code_verifier': verifier, 'redirect_uri': target,
        }))

    def refresh(self, session):
        return self._session(self._request('refresh', {'session_token': session.session_token}))

    def disconnect(self, session):
        self._request('disconnect', {'session_token': session.session_token})

    def _request(self, operation, body):
        request = Request(
            f'{self.backend_url}/v1/tiktok/{operation}',
            data=json.dumps(body).encode('utf-8'),
            headers={
                'Authorization': f'Bearer {self.backend_access_key}',
                'Content-Type': 'application/json',
                'Accept': 'application/json',
                'Cache-Control': 'no-store',
            },
            method='POST',
        )
        try:
            with self.opener.open(request, timeout=25) as response:
                raw = response.read(BODY_LIMIT + 1)
                if len(raw) > BODY_LIMIT:
                    raise ValueError
                payload = json.loads(raw)
        except HTTPError as error:
            with error:
                raise TikTokAuthError(self._error_message(error)) from None
        except (URLError, OSError, ValueError, HTTPException):
            raise TikTokAuthError('Could not reach the TikTok authorization server or read its response.') from None
        if not isinstance(payload, dict):
            raise TikTokAuthError('Invalid response from the TikTok authorization server.')
        return payload

    @staticmethod
    def _error_message(response):
        if response.code == 401:
            return 'The TikTok authorization server rejected its access key.'
        try:
            code = json.loads(response.read(BODY_LIMIT + 1)).get('error')
        except (AttributeError, OSError, ValueError, HTTPException):
            code = None
        if code == 'session_expired':
            return 'The TikTok session expired. Connect the account again.'
        if code == 'scope_not_granted':
            return 'TikTok did not grant the video.publish permission.'
        if code == 'tiktok_rejected':
            return 'TikTok rejected authorization. Check the client key, callback URL and sandbox account.'
        if code == 'invalid_request':
            return 'The authorization server rejected the callback configuration.'
        return 'The TikTok authorization server could not complete this request.'

    @staticmethod
    def _session(payload):
        try:
            access_token = payload['access_token']
            session_token = payload['session_token']
            open_id = payload['open_id']
            expires_at = int(payload['expires_at'])
            scopes = payload['scopes']
            if not all(isinstance(value, str) and value for value in (access_token, session_token, open_id)):
                raise ValueError
            if not isinstance(scopes, list) or scopes != [PUBLISH_SCOPE]:
                raise ValueError
        except (KeyError, ValueError, TypeError, OverflowError):
            raise TikTokAuthError('Invalid session from the TikTok authorization server.') from None
        return TikTokSession(access_token, expires_at, session_token, open_id, tuple(scopes))
