"""Enphase D7/D8 authentication. Only the polling thread uses the local session."""
import base64
import html
import json
import math
import os
import re
import tempfile
import threading
import time
from datetime import datetime

import requests


class EnvoyAuthError(RuntimeError):
    pass


def log(message):
    print(datetime.now().isoformat(timespec="seconds"), message, flush=True)


def expiry(token):
    # Scheduling hint only. The gateway authenticates the JWT.
    try:
        _, payload, _ = token.split(".")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        exp = float(claims["exp"])
        return exp if math.isfinite(exp) else 0
    except (ValueError, KeyError, TypeError, OverflowError):
        return 0


def post(client, url, **kwargs):
    response = client.post(url, timeout=30, allow_redirects=False, **kwargs)
    if response.status_code != 200:
        raise EnvoyAuthError(f"{url.split('/')[-1]} HTTP {response.status_code}")
    return response


def entrez(client, user, password, serial):
    base = "https://entrez.enphaseenergy.com"
    login = client.post(base + "/login", data={"username": user, "password": password},
                        timeout=30, allow_redirects=False)
    if login.status_code not in (200, 302, 303):
        raise EnvoyAuthError(f"login HTTP {login.status_code}")
    page = post(client, base + "/entrez_tokens", data={"serialNum": serial})
    field = re.search(r"<textarea\b[^>]*>(.*?)</textarea>", page.text, re.I | re.S)
    return html.unescape(field.group(1)).strip() if field else ""


def enlighten(client, user, password, serial):
    login = post(client, "https://enlighten.enphaseenergy.com/login/login.json",
                 data={"user[email]": user, "user[password]": password})
    data = login.json()
    if not isinstance(data, dict) or not data.get("session_id"):
        raise EnvoyAuthError("missing session ID")
    return post(client, "https://entrez.enphaseenergy.com/tokens",
                json={"session_id": data["session_id"], "serial_num": serial,
                      "username": user}).text.strip()


class Gateway:
    def __init__(self, host, serial, user, password, manual, path):
        self.host = host
        self.credentials = (user, password, serial)
        self.manual = bool(manual)
        self.path = path
        self.wake = threading.Event()
        self.lock = threading.Lock()
        token = manual
        if not manual:
            try:
                token = path.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeError):
                token = ""
            if expiry(token) <= time.time():
                token = ""
        self.active = (token, requests.Session())
        self.checked = False
        self.rejected = False

    def save(self, token):
        tmp = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.path.parent, mode="w", delete=False) as f:
                tmp = f.name
                f.write(token)
            os.replace(tmp, self.path)
        except OSError:
            log("Token cache write failed")
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    def validate(self, client, token):
        response = client.post(f"https://{self.host}/auth/check_jwt",
                               headers={"Authorization": "Bearer " + token},
                               timeout=5, verify=False, allow_redirects=False)
        return response.status_code

    def refresh(self):
        if not all(self.credentials):
            log("Missing Enphase credentials")
            return False
        for route in (entrez, enlighten):
            try:
                with requests.Session() as cloud:
                    token = route(cloud, *self.credentials)
                if not re.fullmatch(r"[\w-]+\.[\w-]+\.[\w-]+", token, re.ASCII) or expiry(token) <= time.time():
                    raise EnvoyAuthError("invalid or expired JWT")
                local = requests.Session()
                status = self.validate(local, token)
                if status != 200:
                    local.close()
                    raise EnvoyAuthError(f"gateway check HTTP {status}")
                with self.lock:
                    self.active = (token, local)
                    self.checked = True
                    self.rejected = False
                    self.wake.clear()
                self.save(token)
                log(f"{route.__name__}: new token accepted by Envoy")
                return True
            except EnvoyAuthError as exc:
                log(f"{route.__name__}: {exc}")
            except (requests.RequestException, ValueError) as exc:
                log(f"{route.__name__}: {type(exc).__name__}")
        return False

    def run(self):
        if self.manual:
            return
        while True:
            delay = expiry(self.active[0]) - time.time() - 300
            if delay > 0 and not self.wake.wait(min(delay, 3600)):
                continue
            self.wake.clear()
            try:
                if self.refresh():
                    if expiry(self.active[0]) <= time.time() + 300:
                        time.sleep(60)
                    continue
            except Exception as exc:
                log(f"Refresh failed: {type(exc).__name__}")
            log("Keeping existing session. Retrying in 60 seconds")
            time.sleep(60)

    def get(self, url, timeout=5):
        with self.lock:
            current = self.active
            token, client = current
            first = not self.checked
            self.checked = True
            if not token or self.rejected:
                raise EnvoyAuthError("Waiting for a valid Envoy token")
        headers = {"Authorization": "Bearer " + token}
        if first:
            self.validate(client, token)
        response = client.get(url, headers=headers, timeout=timeout, verify=False, allow_redirects=False)
        if response.status_code == 401 and not first:
            if self.validate(client, token) == 200:
                response = client.get(url, headers=headers, timeout=timeout, verify=False, allow_redirects=False)
        if response.status_code == 401 and not self.manual:
            with self.lock:
                if self.active is current:
                    self.rejected = True
                    self.wake.set()
            raise EnvoyAuthError("Gateway rejected session (401), requesting refresh")
        if response.status_code in (401, 403):
            raise EnvoyAuthError(f"Check token and permissions (HTTP {response.status_code})")
        return response, headers, client
