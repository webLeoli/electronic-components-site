"""Local stand-ins for Google's Search Console API (plus its OAuth token endpoint) and for
an OpenAI-compatible chat API. The agent talks to them with the real client libraries
(google-auth, the openai SDK) over real HTTP, so the wire format is what gets tested.
The Google side validates every request against Google's own API description."""
import base64
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote

DISCOVERY = json.loads((Path(__file__).parent / "fixtures" / "gsc-discovery.json").read_text())
DIMENSIONS = {"date", "query", "page", "country", "device", "searchAppearance"}


def _methods(resources):
    for resource in resources.values():
        for method in resource.get("methods", {}).values():
            yield method
        yield from _methods(resource.get("resources", {}))


def discovery_method(http_method, path):
    """The API method Google documents for this request, or None if there is no such thing."""
    for m in _methods(DISCOVERY["resources"]):
        pattern = "^/" + re.sub(r"\\\{[^}]+\\\}", "([^/]+)", re.escape(m["path"])) + "$"
        if m["httpMethod"] == http_method and re.match(pattern, path):
            return m
    return None


class Server:
    def __init__(self, handler):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.httpd.owner = self
        self.httpd.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"
        self.requests = []
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class _Json(BaseHTTPRequestHandler):
    def reply(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length", 0)))

    def log_message(self, *args):
        pass


class _Google(_Json):
    def do_POST(self):
        g = self.server.owner
        raw = self.body()
        if self.path == "/token":
            form = parse_qs(raw.decode())
            claims = json.loads(base64.urlsafe_b64decode(form["assertion"][0].split(".")[1] + "=="))
            g.token_requests.append({"grant_type": form["grant_type"][0], **claims})
            return self.reply(200, {"access_token": g.token, "expires_in": 3600, "token_type": "Bearer"})
        if self.headers.get("Authorization") != f"Bearer {g.token}":
            return self.reply(401, {"error": {"code": 401, "status": "UNAUTHENTICATED"}})
        method = discovery_method("POST", self.path)
        if method is None:
            return self.reply(404, {"error": {"code": 404, "message": f"no such method: {self.path}"}})
        body = json.loads(raw)
        schema = DISCOVERY["schemas"][method["request"]["$ref"]]["properties"]
        unknown = set(body) - set(schema)
        if unknown:
            return self.reply(400, {"error": {"code": 400, "message": f"unknown fields {sorted(unknown)}"}})
        g.requests.append((method["id"], self.path, body))
        if method["id"] == "webmasters.searchanalytics.query":
            return self.reply(*g.analytics(unquote(self.path.split("/")[4]), body))
        return self.reply(*g.inspection(body))


class FakeGoogle(Server):
    """`rows(dimensions, start_date)` supplies analytics rows; `status(url)` supplies the
    indexStatusResult for an inspected URL."""

    def __init__(self, property_name, rows, status):
        super().__init__(_Google)
        self.property, self.rows, self.status = property_name, rows, status
        self.token, self.token_requests, self.inspect_quota = "test-access-token", [], 10**9

    def analytics(self, site, body):
        if site != self.property:
            return 403, {"error": {"code": 403, "message": "User does not have sufficient permission for site"}}
        dates_ok = all(re.fullmatch(r"\d{4}-\d\d-\d\d", body.get(k, "")) for k in ("startDate", "endDate"))
        limit, start = body.get("rowLimit", 1000), body.get("startRow", 0)
        if not dates_ok or not 1 <= limit <= 25000 or start < 0 or set(body.get("dimensions", [])) - DIMENSIONS:
            return 400, {"error": {"code": 400, "message": "invalid request"}}
        rows = self.rows(tuple(body.get("dimensions", [])), body["startDate"])[start:start + limit]
        payload = {"responseAggregationType": "byPage"}
        if rows:                                         # the real API omits `rows` when there are none
            payload["rows"] = [{"keys": list(keys), "clicks": c, "impressions": i, "ctr": c / i if i else 0, "position": p}
                               for keys, c, i, p in rows]
        return 200, payload

    def inspection(self, body):
        if set(body) != {"inspectionUrl", "siteUrl"} or body["siteUrl"] != self.property:
            return 400, {"error": {"code": 400, "message": "invalid request"}}
        if sum(1 for r in self.requests if r[0] == "searchconsole.urlInspection.index.inspect") > self.inspect_quota:
            return 429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}
        return 200, {"inspectionResult": {"inspectionResultLink": "https://search.google.com/search-console/inspect",
                                          "indexStatusResult": self.status(body["inspectionUrl"])}}

    def service_account_file(self, tmp_path):
        """A service-account key file like the one Google issues, with a throwaway key and
        its token endpoint pointed at this server."""
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
        path = tmp_path / "service-account.json"
        path.write_text(json.dumps({
            "type": "service_account", "project_id": "test", "private_key_id": "k1", "private_key": pem,
            "client_email": "seo-agent@test.iam.gserviceaccount.com", "client_id": "1",
            "token_uri": self.base + "/token"}))
        return path


class _Chat(_Json):
    def do_POST(self):
        llm = self.server.owner
        body = json.loads(self.body())
        llm.requests.append({"path": self.path, "auth": self.headers.get("Authorization"), **body})
        if not self.path.endswith("/chat/completions"):
            return self.reply(404, {"error": {"message": "not found"}})
        script = llm.replies.get(body.get("model"), [])
        if not script:
            return self.reply(400, {"error": {"message": f"The model `{body.get('model')}` does not exist", "type": "invalid_request_error"}})
        reply = script.pop(0)
        if callable(reply):                              # a scripted model that reads the request
            reply = reply(body)
        if isinstance(reply, int):
            return self.reply(reply, {"error": {"message": "scripted failure", "type": "invalid_request_error"}})
        usage = {"prompt_tokens": 1200, "completion_tokens": 150, "total_tokens": 1350}
        if self.path.startswith("/deepseek"):            # the two vendors report cache hits differently
            usage.update(prompt_cache_hit_tokens=1000, prompt_cache_miss_tokens=200)
        else:
            usage["prompt_tokens_details"] = {"cached_tokens": 1024}
        self.reply(200, {"id": "chatcmpl-1", "object": "chat.completion", "created": 1, "model": body["model"],
                         "choices": [{"index": 0, "finish_reason": "stop",
                                      "message": {"role": "assistant", "content": reply}}], "usage": usage})


class FakeLLM(Server):
    """`replies[model]` is a queue of answers (text), HTTP error codes, or functions of the request body
    that return either."""

    def __init__(self):
        super().__init__(_Chat)
        self.replies = {}
