"""HTTPS with the system's certificate authorities.

Decky's bundled Python looks for its certificates where its build system put them. On CachyOS
none were found: installing the Steam emulator failed with CERTIFICATE_VERIFY_FAILED. The system bundle is used when it
exists; verification is never turned off."""
from __future__ import annotations

import os
import ssl
import urllib.request

BUNDLES = ('/etc/ssl/certs/ca-certificates.crt',      # Arch, CachyOS, SteamOS, Debian, Ubuntu
           '/etc/pki/tls/certs/ca-bundle.crt',         # Fedora, Bazzite
           '/etc/ssl/ca-bundle.pem',                   # openSUSE
           '/etc/ssl/cert.pem')                        # Alpine, macOS


def bundle(candidates=BUNDLES) -> str:
    return next((path for path in candidates if os.path.isfile(path)), '')


def context(candidates=BUNDLES) -> ssl.SSLContext:
    found = bundle(candidates)
    return ssl.create_default_context(cafile=found) if found else ssl.create_default_context()


def urlopen(url, timeout=60):
    return urllib.request.urlopen(url, timeout=timeout, context=context())


def opener():
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=context()))
