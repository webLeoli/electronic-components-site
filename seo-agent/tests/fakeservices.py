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


# ----------------------------------------------------------------------------- GitHub: pull requests

GITHUB = json.loads((Path(__file__).parent / "fixtures" / "github-pulls.json").read_text())
JSON_TYPES = {"string": str, "boolean": bool, "integer": int}


def github_operation(method, path):
    """(the operation GitHub documents for this request, its path values), or (None, {})."""
    for key, op in GITHUB["operations"].items():
        verb, template = key.split(" ", 1)
        pattern = "^" + re.sub(r"\\\{([^}]+)\\\}", r"(?P<\1>[^/]+)", re.escape(template)) + "$"
        hit = re.match(pattern, path)
        if verb == method and hit:
            return op, hit.groupdict()
    return None, {}


def github_request_problems(op, query, body):
    """Why GitHub's own description of the operation does not allow this request."""
    problems = []
    allowed = {p["name"]: p for p in op["parameters"] if p["in"] == "query"}
    for name, values in query.items():
        if name not in allowed:
            problems.append(f"unknown query parameter {name}")
            continue
        for value in values:
            if "enum" in allowed[name] and value not in allowed[name]["enum"]:
                problems.append(f"{name}={value} is not one of {allowed[name]['enum']}")
            if allowed[name]["type"] == "integer" and not value.isdigit():
                problems.append(f"{name}={value} is not a number")
    spec = op.get("requestBody")
    if spec is None:
        if body is not None:
            problems.append("this operation takes no body")
        return problems
    if not isinstance(body, dict):
        return problems + ["the body is not a JSON object"]
    problems += [f"{name} is required" for name in spec["required"] if name not in body]
    for name, value in body.items():
        if name not in spec["properties"]:
            problems.append(f"unknown property {name}")
        elif not isinstance(value, JSON_TYPES[spec["properties"][name]["type"]]) or (isinstance(value, bool) and spec["properties"][name]["type"] == "integer"):
            problems.append(f"{name} is not a {spec['properties'][name]['type']}")
    return problems


def _documented(op, payload):
    """Fail the test run when the stand-in answers with a field GitHub does not document: the client
    must not be able to pass by reading something the real service never sends."""
    shape = op["response"].get("items", op["response"])
    for item in payload if isinstance(payload, list) else [payload]:
        for name, value in item.items():
            assert name in shape["properties"], f"the stand-in answers with an undocumented field: {name}"
            sub = shape["properties"][name].get("properties")
            if sub and isinstance(value, dict):
                assert set(value) <= set(sub), f"the stand-in answers with undocumented fields in {name}: {set(value) - set(sub)}"
    return payload


class _Hub(_Json):
    def do_GET(self):
        self.answer("GET", None)

    def do_POST(self):
        raw = self.body()
        try:
            self.answer("POST", json.loads(raw))
        except ValueError:
            self.reply(400, {"message": "Problems parsing JSON"})

    def answer(self, method, body):
        hub = self.server.owner
        path, _, query = self.path.partition("?")
        query = parse_qs(query, keep_blank_values=True)
        hub.requests.append({"method": method, "path": path, "query": query, "body": body, "auth": self.headers.get("Authorization"),
                             "agent": self.headers.get("User-Agent"), "accept": self.headers.get("Accept"),
                             "version": self.headers.get("X-GitHub-Api-Version")})
        if self.headers.get("Authorization") != f"Bearer {hub.token}":
            return self.reply(401, {"message": "Bad credentials"})
        op, where = github_operation(method, path)
        if op is None or f"{where['owner']}/{where['repo']}" != hub.repository:
            return self.reply(404, {"message": "Not Found"})
        problems = github_request_problems(op, query, body)
        if problems:
            hub.invalid.append((method, path, problems))
            return self.reply(422, {"message": "Validation Failed", "errors": [{"message": p} for p in problems]})
        scripted = hub.fail.pop(op["operationId"], None)
        if scripted:
            return self.reply(scripted, {"message": "scripted failure"})
        status, payload = getattr(hub, op["operationId"].replace("/", "_").replace("-", "_"))(where, query, body)
        self.reply(status, _documented(op, payload) if status < 300 else payload)


class FakeGitHub(Server):
    """GitHub's pull request API over a bare repository on disk. Every request is checked against
    GitHub's own description of the operation (fixtures/github-pulls.json); what it answers about
    commits and changed files is read from the repository, so a wrong push shows.

    fail[operationId] = an HTTP status to answer once. ignore_draft: opens ready pull requests, as a
    service without drafts would. on_create(pull): runs right after a pull request is opened."""

    def __init__(self, repository, bare, token):
        super().__init__(_Hub)
        self.repository, self.bare, self.token = repository, str(bare), token
        self.pulls, self.invalid, self.fail = [], [], {}
        self.ignore_draft, self.on_create = False, None

    def git(self, *args):
        import subprocess
        done = subprocess.run(["git", "-C", self.bare, *args], capture_output=True, text=True)
        return done.stdout.strip() if done.returncode == 0 else None

    def _shape(self, pull, full):
        owner = self.repository.split("/")[0]
        side = lambda ref: {"label": f"{owner}:{ref}", "ref": ref, "sha": self.git("rev-parse", f"refs/heads/{ref}") or ""}
        out = {"number": pull["number"], "state": pull["state"], "draft": pull["draft"], "title": pull["title"], "body": pull["body"],
               "html_url": f"https://github.example/{self.repository}/pull/{pull['number']}", "merged_at": pull["merged_at"],
               "head": side(pull["head"]), "base": side(pull["base"])}
        if full:
            out["merged"] = pull["merged_at"] is not None
        return out

    def pulls_list(self, where, query, body):
        state = query.get("state", ["open"])[0]
        head = query.get("head", [None])[0]
        base = query.get("base", [None])[0]
        owner = self.repository.split("/")[0]
        hits = [p for p in self.pulls if state in ("all", p["state"]) and (head is None or head == f"{owner}:{p['head']}")
                and (base is None or base == p["base"])]
        per_page, page = int(query.get("per_page", ["30"])[0]), int(query.get("page", ["1"])[0])
        hits = sorted(hits, key=lambda p: -p["number"])[(page - 1) * per_page: page * per_page]
        return 200, [self._shape(p, False) for p in hits]

    def pulls_create(self, where, query, body):
        head, base = body["head"].split(":")[-1], body["base"]
        invalid = lambda field, message: (422, {"message": "Validation Failed", "errors": [{"resource": "PullRequest", "field": field, "code": "invalid",
                                                                                           "message": message}]})
        if self.git("rev-parse", "--verify", f"refs/heads/{base}") is None:
            return invalid("base", "base is invalid")
        if self.git("rev-parse", "--verify", f"refs/heads/{head}") is None:
            return invalid("head", "head is invalid")
        if not self.git("rev-list", f"refs/heads/{base}..refs/heads/{head}"):
            return invalid("head", f"No commits between {base} and {head}")
        if any(p["state"] == "open" and p["head"] == head and p["base"] == base for p in self.pulls):
            return invalid("head", f"A pull request already exists for {self.repository.split('/')[0]}:{head}.")
        pull = {"number": len(self.pulls) + 1, "state": "open", "draft": bool(body.get("draft")) and not self.ignore_draft,
                "title": body.get("title", ""), "body": body.get("body"), "head": head, "base": base, "merged_at": None}
        self.pulls.append(pull)
        if self.on_create:
            self.on_create(pull)
        return 201, self._shape(pull, True)

    def _pull(self, where):
        return next((p for p in self.pulls if str(p["number"]) == where["pull_number"]), None)

    def pulls_get(self, where, query, body):
        pull = self._pull(where)
        return (200, self._shape(pull, True)) if pull else (404, {"message": "Not Found"})

    def pulls_list_files(self, where, query, body):
        pull = self._pull(where)
        if pull is None:
            return 404, {"message": "Not Found"}
        fork = self.git("merge-base", f"refs/heads/{pull['base']}", f"refs/heads/{pull['head']}")
        lines = (self.git("diff", "--name-status", "--no-renames", fork, f"refs/heads/{pull['head']}") or "").splitlines()
        files = []
        for line in lines:
            letter, name = line.split("\t", 1)
            files.append({"sha": self.git("rev-parse", f"refs/heads/{pull['head']}:{name}") or "0" * 40, "filename": name,
                          "status": {"A": "added", "M": "modified", "D": "removed"}[letter[0]], "additions": 1, "deletions": 0, "changes": 1,
                          "blob_url": f"https://github.example/{self.repository}/blob/x/{name}",
                          "raw_url": f"https://github.example/{self.repository}/raw/x/{name}",
                          "contents_url": f"https://api.github.example/repos/{self.repository}/contents/{name}"})
        per_page, page = int(query.get("per_page", ["30"])[0]), int(query.get("page", ["1"])[0])
        return 200, files[(page - 1) * per_page: page * per_page]

    def person_closes(self, number, merged=False):
        """What a person does on the site: close a pull request, or merge it."""
        pull = next(p for p in self.pulls if p["number"] == number)
        pull.update(state="closed", merged_at="2026-12-21T09:00:00Z" if merged else None)
