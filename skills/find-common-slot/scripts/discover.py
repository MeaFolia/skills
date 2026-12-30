"""Small, dependency-free client for the MeaFolia scheduling API. Python 3.8+."""
import argparse
import http.client
import ipaddress
import json
import os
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


def _is_ip(host):
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _parse_origin(origin):
    try:
        u = urlsplit(origin)
        need(origin.isascii() and all(32 < ord(c) < 127 for c in origin) and
             u.path in ("", "/") and not u.query and not u.fragment and
             u.hostname and u.username is None and u.password is None and
             u.netloc == u.hostname + ((":" + str(u.port)) if u.port is not None else "") and
             u.port != 0 and re.fullmatch("[a-z0-9.-]+", u.hostname) and
             origin == u.scheme + "://" + u.netloc + u.path)
        # Cleartext is limited to local loopback demonstrations.
        need(u.scheme == "https" or (u.scheme == "http" and ipaddress.ip_address(u.hostname).is_loopback))
    except (ValueError, AttributeError):
        raise Problem("invalid_origin") from None
    conn_cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    return origin.rstrip("/"), u.scheme, u.hostname, u.port, conn_cls


def _trusted_api_origin(entry_parsed, candidate_origin, explicit_api_origin=None):
    try:
        cand = _parse_origin(candidate_origin)
    except Problem:
        return None
    if cand[0] == entry_parsed[0]:
        return cand
    if explicit_api_origin is not None and cand[0] == explicit_api_origin[0]:
        return cand
    # Official web-to-API split: https://<domain> -> https://api.<domain> (same HTTPS scheme, default port).
    if (entry_parsed[1] == "https" and cand[1] == "https"
            and entry_parsed[3] is None and cand[3] is None
            and not _is_ip(entry_parsed[2]) and not entry_parsed[2].endswith(".invalid")
            and cand[2] == "api." + entry_parsed[2]):
        return cand
    return None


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

    def __init__(self, origin, api_origin=None):
        self._entry = _parse_origin(origin)
        self._explicit_api = _parse_origin(api_origin) if api_origin else None
        self._api = self._explicit_api or self._entry
        self.origin = self._entry[0]
        self.api_origin = self._api[0]
        self.connection = self._entry[4]
        self.host, self.port = self._entry[2], self._entry[3]

    def _json_target(self, target, path, body=None, media="application/json"):
        _, scheme, host, port, conn_cls = target
        proxy = None
        if scheme == "https" and not _is_ip(host):
            no_proxy = (os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or "").lower()
            bypassed = any(
                item == "*" or host == item.lstrip(".") or host.endswith("." + item.lstrip("."))
                for item in (p.strip().split(":", 1)[0] for p in no_proxy.split(",") if p.strip())
            )
            raw_proxy = "" if bypassed else (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "").strip()
            if raw_proxy:
                pu = urlsplit(raw_proxy if "://" in raw_proxy else "http://" + raw_proxy)
                need(pu.scheme in ("http", "https") and pu.hostname and pu.username is None and pu.password is None, "invalid_proxy")
                proxy = (pu.hostname, pu.port or (443 if pu.scheme == "https" else 8080))
        if proxy is not None:
            conn = conn_cls(proxy[0], proxy[1], timeout=10)
            conn.set_tunnel(host, port or 443)
        else:
            conn = conn_cls(host, port, timeout=10)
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

    def _json(self, path, body=None, media="application/json"):
        return self._json_target(self._api, path, body=body, media=media)

    def discover(self):
        # Endpoint and operation allowlists are local. Catalog text cannot grant access.
        try:
            index = self._json_target(self._entry, "/.well-known/api-catalog", media="application/linkset+json")
            matched = []
            for row in index["linkset"]:
                anchor = row["anchor"]
                if not isinstance(anchor, str) or not anchor.endswith("/v1/public"):
                    continue
                cand = _trusted_api_origin(self._entry, anchor[:-len("/v1/public")], self._explicit_api)
                if cand is not None:
                    matched.append((row, cand))
            need(len(matched) == 1, "unknown_catalog")
            link_row, api_target = matched[0]
            desc = link_row["service-desc"]
            need(len(desc) == 1 and desc[0]["href"] == api_target[0] + "/openapi.json", "unknown_description")
            spec = self._json_target(api_target, "/openapi.json")
            need(spec["servers"][0]["url"].rstrip("/") == api_target[0], "unexpected_server")
            for path, verb, op in (("/v1/public/modules", "get", "searchPublic"),
                                   ("/v1/public/runs", "post", "runPublic")):
                obj = spec["paths"][path][verb]
                need(obj["operationId"] == op and obj["security"] == [], "changed_contract")
            self._api = api_target
            self.api_origin = api_target[0]
            catalog = self._json_target(api_target, "/v1/public/modules?tag=scheduling")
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
    parser = argparse.ArgumentParser(description="Discover a trusted MeaFolia scheduling endpoint and try a synthetic input.")
    parser.add_argument("origin", help="Base URL supplied by the operator (e.g. https://meafolia.com or https://api.meafolia.com)")
    parser.add_argument("--api-origin", default=None, help="Optional explicit API origin for local/staging split-origin tests")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="Discover without a POST")
    mode.add_argument("--stdin", action="store_true", help="Read one anonymous request object")
    mode.add_argument("--minutes", type=int, default=30)
    opts = parser.parse_args()
    client = Client(opts.origin, api_origin=opts.api_origin)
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
