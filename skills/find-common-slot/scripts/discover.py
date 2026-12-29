"""Small, dependency-free client for the MeaFolia scheduling preview. Python 3.8+."""
import argparse
import http.client
import ipaddress
import json
import re
import sys
from urllib.parse import urlsplit

MODULE = "schedule.find_slots"
VERSION = "1.0.0"
MAX_DOCUMENT = 131072
MAX_INPUT = 4096


class Problem(ValueError):
    """Stable error code, with no request or response content."""


def need(test, code="invalid_request"):
    if not test:
        raise Problem(code)


def unique(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result)
        result[key] = value
    return result


def decode(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=lambda value: need(False))
    except (ValueError, RecursionError, UnicodeError):
        raise Problem("invalid_request") from None


def validate(request):
    need(type(request) is dict and set(request) == {"module", "version", "input"})
    name, version = request["module"], request["version"]
    need(type(name) is str and len(name) <= 96 and
         re.fullmatch(r"[a-z][a-z0-9-]{0,30}(?:\.[a-z][a-z0-9_]{0,30}){1,4}", name))
    need(type(version) is str and len(version) <= 32 and
         re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version))
    inputs = request["input"]
    need(type(inputs) is dict and set(inputs) == {"windows", "duration_minutes"})
    duration = inputs["duration_minutes"]
    need(type(duration) is int and 1 <= duration <= 240)
    windows = inputs["windows"]
    need(type(windows) is list and 2 <= len(windows) <= 8)
    for window in windows:
        need(type(window) is dict and set(window) == {"start_minute", "end_minute"})
        a, b = window["start_minute"], window["end_minute"]
        need(type(a) is int and type(b) is int and 0 <= a < b <= 1440)
    need((name, version) == (MODULE, VERSION), "not_found")
    return inputs


def sample(minutes=30):
    return {"module": MODULE, "version": VERSION,
            "input": {"windows": [{"start_minute": 540, "end_minute": 630},
                                  {"start_minute": 570, "end_minute": 660}],
                      "duration_minutes": minutes}}


class Client:
    """Only use a trusted origin supplied by the operator. No redirects or cookies."""

    def __init__(self, origin):
        try:
            u = urlsplit(origin)
            need(origin.isascii() and all(32 < ord(c) < 127 for c in origin) and
                 u.path in ("", "/") and not u.query and not u.fragment and
                 u.hostname and u.username is None and u.password is None and
                 u.netloc == u.hostname + ((":" + str(u.port)) if u.port is not None else "") and
                 u.port != 0 and re.fullmatch("[a-z0-9.-]+", u.hostname) and
                 origin == u.scheme + "://" + u.netloc + u.path)
            # Cleartext is limited to the local demonstration.
            need(u.scheme == "https" or (u.scheme == "http" and ipaddress.ip_address(u.hostname).is_loopback))
        except (ValueError, AttributeError):
            raise Problem("invalid_origin") from None
        self.origin = origin.rstrip("/")
        self.connection = (http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection)
        self.host, self.port = u.hostname, u.port

    def _json(self, path, body=None, media="application/json"):
        conn = self.connection(self.host, self.port, timeout=5)
        headers = {"Accept": media, "Connection": "close"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            conn.request("GET" if body is None else "POST", path, body=body, headers=headers)
            resp = conn.getresponse()
            need(resp.status == 200, {400: "invalid_request", 404: "not_found", 429: "rate_limited",
                                      503: "unavailable"}.get(resp.status, "unexpected_status"))
            need(resp.headers.get_content_type() == media, "invalid_response")
            raw = resp.read(MAX_DOCUMENT + 1)
            need(len(raw) <= MAX_DOCUMENT, "invalid_response")
            result = decode(raw)
            need(type(result) is dict, "invalid_response")
            return result
        except (OSError, http.client.HTTPException):
            raise Problem("unavailable") from None
        finally:
            conn.close()

    def discover(self):
        # Endpoint and operation allowlists are local. Catalog text cannot grant access.
        try:
            index = self._json("/.well-known/api-catalog", media="application/linkset+json")
            links = [row for row in index["linkset"] if row["anchor"] == self.origin + "/v1/public"]
            need(len(links) == 1, "unknown_catalog")
            desc = links[0]["service-desc"]
            need(len(desc) == 1 and desc[0]["href"] == self.origin + "/openapi.json", "unknown_description")
            spec = self._json("/openapi.json")
            need(spec["servers"][0]["url"] == self.origin, "unexpected_server")
            for path, verb, op in (("/v1/public/modules", "get", "searchPublic"),
                                   ("/v1/public/runs", "post", "runPublic")):
                obj = spec["paths"][path][verb]
                need(obj["operationId"] == op and obj["security"] == [], "changed_contract")
            catalog = self._json("/v1/public/modules?tag=scheduling")
            rows = [m for m in catalog["modules"] if (m["module"], m["version"]) == (MODULE, VERSION)]
            need(len(rows) == 1, "not_found")
            m = rows[0]
            need(m["operation"] == "runPublic" and m["effect"] == "none" and m["tag"] == "scheduling"
                 and m["data_class"] == "minute_offsets_only"
                 and type(m["fee_minor"]) is int and m["fee_minor"] == 0, "policy_mismatch")
            return {k: m[k] for k in ("module", "version", "tag", "operation", "data_class", "effect", "fee_minor")}
        except (KeyError, IndexError, TypeError):
            raise Problem("invalid_response") from None

    def run(self, request):
        inputs = validate(request)
        payload = json.dumps(request, separators=(",", ":"), allow_nan=False).encode()
        need(len(payload) <= MAX_INPUT)
        self.discover()
        result = self._json("/v1/public/runs", payload)
        # This preview pins one deterministic rule. Never pass arbitrary response fields to an agent.
        start = max(w["start_minute"] for w in inputs["windows"])
        end = start + inputs["duration_minutes"]
        fits = end <= min(w["end_minute"] for w in inputs["windows"])
        expected = {"module": MODULE, "version": VERSION, "fee_minor": 0,
                    "slot": {"start_minute": start, "end_minute": end} if fits else None,
                    "reason": "found" if fits else "no_overlap"}
        need(json.dumps(result, sort_keys=True) == json.dumps(expected, sort_keys=True), "unexpected_result")
        return result


def main():
    parser = argparse.ArgumentParser(description="Discover a trusted scheduling preview and try a synthetic input.")
    parser.add_argument("origin", help="Base URL supplied by the operator")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="Discover without a POST")
    mode.add_argument("--stdin", action="store_true", help="Read one anonymous request object")
    mode.add_argument("--minutes", type=int, default=30)
    opts = parser.parse_args()
    client = Client(opts.origin)
    if opts.list:
        result = client.discover()
    elif opts.stdin:
        raw = sys.stdin.buffer.read(MAX_INPUT + 1)
        need(len(raw) <= MAX_INPUT)
        result = client.run(decode(raw))
    else:
        result = client.run(sample(opts.minutes))
    print(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except Problem as exc:
        print(json.dumps({"code": str(exc)}), file=sys.stderr)
        sys.exit(1)
