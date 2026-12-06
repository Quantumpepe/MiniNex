"""Read-only OTA publication gate; missing/mismatched deployment fails closed."""
import argparse
import json
import time
from urllib.request import Request, urlopen

BASE = "https://mininex-backend.onrender.com"


def read_json(path):
    request = Request(BASE+path, headers={"Accept": "application/json", "Cache-Control": "no-cache"})
    with urlopen(request, timeout=5) as response:
        if response.status != 200:
            raise ValueError("Backend not ready")
        raw = response.read(4_000_001)
        if len(raw) > 4_000_000:
            raise ValueError("Oversized readiness response")
        return json.loads(raw)


def ready(commit, reader=read_json):
    if len(commit)!=40 or any(c not in "0123456789abcdef" for c in commit):
        raise ValueError("Exact Git commit required")
    health=reader("/health")
    if type(health) is not dict or health.get("status")!="ok" or health.get("build_commit")!=commit:
        return False
    schema=reader("/openapi.json")
    paths=schema.get("paths", {}) if type(schema) is dict else {}
    route=paths.get("/api/live/home-history", {}) if type(paths) is dict else {}
    return type(route) is dict and type(route.get("get")) is dict


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--commit",required=True)
    args=parser.parse_args()
    deadline=time.monotonic()+600
    while time.monotonic()<deadline:
        try:
            if ready(args.commit):
                print("Expected backend commit and LIVE history API are ready.")
                return
        except (OSError,ValueError,TypeError):
            pass
        print("Waiting for expected backend revision; OTA remains unpublished.",flush=True)
        time.sleep(10)
    raise SystemExit("Backend readiness not verified; OTA publication blocked.")


if __name__=="__main__":
    main()
