"""Read-only checks against a running PropLens deployment."""

import argparse
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def request(base_url: str, path: str, *, payload: dict | None = None) -> tuple[int, bytes]:
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    try:
        with urlopen(Request(base_url.rstrip("/") + path, data=data, headers=headers), timeout=90) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()
    base_url: str = args.base_url

    status, body = request(base_url, "/healthz")
    assert status == 200 and json.loads(body)["status"] == "ok", "Database health failed"
    print("PASS database health")

    status, body = request(base_url, "/")
    assert status == 200 and b"Find a place that" in body and b"PROP-001" in body, "Homepage or featured homes failed"
    print("PASS homepage and featured homes")

    status, body = request(base_url, "/privacy")
    assert status == 200 and b"Google supplies a stable account identifier" in body, "Data notice failed"
    print("PASS data notice")

    query = urlencode({"query": "2 BHK in Gurgaon under 30000 near metro"})
    status, body = request(base_url, f"/explore?{query}")
    assert status == 200 and b"PROP-001" in body and b"Sample listing" in body, "Search page failed"
    print("PASS filtered search page")

    status, body = request(base_url, "/properties/PROP-001")
    assert status == 200 and b"Fictional sample home" in body, "Property detail failed"
    print("PASS sample property detail")

    status, body = request(base_url, "/compare?listing_id=PROP-001&listing_id=PROP-002")
    assert status == 200 and b"Make the right move" in body, "Comparison failed"
    print("PASS comparison")

    status, body = request(base_url, "/api/v1/search", payload={"query": "2 BHK in Gurgaon under 30000 near metro", "limit": 3})
    response = json.loads(body)
    assert status == 200 and response["results"] and all(item["source"] == item["listing_id"] for item in response["results"]), "Grounded search API failed"
    print("PASS grounded search API")

    status, _ = request(base_url, "/api/v1/search", payload={"query": "ok", "limit": 100})
    assert status == 422, "Invalid API input was accepted"
    print("PASS invalid input rejection")


if __name__ == "__main__":
    main()
