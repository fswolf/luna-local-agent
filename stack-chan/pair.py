#!/usr/bin/env python3
"""Exchange an authorized one-time station code for a device token over HTTPS."""
import argparse
import getpass
import http.client
from http.cookies import SimpleCookie, CookieError
import re
import ssl
from urllib.parse import urlencode, urlsplit


def pair(origin, ca, code):
    origin = urlsplit(origin)
    if (origin.scheme != "https" or not origin.hostname or origin.username or
            origin.password or origin.path not in ("", "/") or origin.query or origin.fragment):
        raise ValueError("Use the HTTPS station origin only, without the pairing path")
    ctx = ssl.create_default_context(cafile=ca)
    conn = http.client.HTTPSConnection(origin.hostname, origin.port or 443,
                                       context=ctx, timeout=8)
    try:
        conn.request("GET", "/pair?" + urlencode({"code": code}))
        response = conn.getresponse()
        cookie = SimpleCookie()
        for key, value in response.getheaders():
            if key.lower() == "set-cookie":
                cookie.load(value)
        value = cookie.get("luna_station")
        if response.status != 303 or not value or not re.fullmatch(r"[A-Za-z0-9_-]+", value.value):
            raise ValueError(f"Pairing failed (HTTP {response.status}). Check the origin and use a fresh code.")
        return value.value
    finally:
        conn.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("origin", help="HTTPS station origin, e.g. https://192.168.1.20:8793")
    cli.add_argument("ca", help="path to the verified certificate, not the private key")
    args = cli.parse_args()
    try:
        value = pair(args.origin, args.ca, getpass.getpass("One-time pairing code: ").strip())
    except (ValueError, OSError, CookieError, http.client.HTTPException) as error:
        cli.exit(1, f"{error}\n")
    print("The device token, for LUNA_TOKEN in firmware/station_settings.h:")
    print(value)


if __name__ == "__main__":
    main()
