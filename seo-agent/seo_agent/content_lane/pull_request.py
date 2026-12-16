"""The data file of a family, proposed to the site as a draft pull request (flow figure 11, "合并和发布").

This is the last thing the content lane does and the one place where it writes outside its own
folder. What it may do there is narrow, and every limit is a rule of its own:

    one file     the commit adds or replaces exactly one file, <data_dir>/<family>.json. It is built
                 on the remote's base branch as that is now, without a working tree: nothing a
                 person has lying around in their checkout can get into it.
    one branch   it is pushed to <prefix><family>-<content number>, never to the base branch and
                 never by force.
    a draft      the pull request is opened as a draft. Nothing here merges one or marks it ready.
    once         the branch name carries the content number, so the same content is not proposed
                 twice, and a pull request a person closed is not opened again.
    read back    what GitHub says was opened is compared with what was sent.

It runs only when the release gate has nothing left (release.standing). A person merges, and a
person publishes.
"""
import json
import os
import re
import string
import subprocess
import tempfile
from pathlib import PurePosixPath
from urllib.parse import urlsplit

import requests

from . import release

FAMILY_KEY = re.compile(r"[a-z0-9][a-z0-9-]*")
PREFIX = re.compile(r"[a-z0-9][a-z0-9-]*/")
REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+")
REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")
SECRET = re.compile(r"//[^/@\s]+@")          # credentials inside an address, as git prints it in an error
UNDER = ("src", "data")                       # the site's folder for data files; the lane writes in a folder of its own below it
AGENT = "content-lane/0.1"
PAGES = 10                                    # of 100 pull requests each: enough to see every open one


class GitError(Exception):
    pass


class GitHubError(Exception):
    pass


def settings_problems(settings, family_key):
    """Why the registered settings (config.yaml, `publish`) cannot be used. Each of these is a limit
    on where the lane may write; a setting outside it is refused, not corrected."""
    problems = []
    if not isinstance(settings, dict):
        return ["config.yaml has no `publish` section"]
    get = lambda name: settings.get(name) if isinstance(settings.get(name), str) else ""
    if not REF.fullmatch(get("remote")):
        problems.append("`remote` is not the name of a git remote")
    if not REF.fullmatch(get("base")):
        problems.append("`base` is not a branch name")
    if not PREFIX.fullmatch(get("branch_prefix")):
        problems.append("`branch_prefix` has to be a word and a slash (content/): the lane pushes to branches under it and nowhere else")
    elif get("base").startswith(get("branch_prefix")):
        problems.append("`base` lies under `branch_prefix`: the lane would be allowed to push to the base branch")
    parts = PurePosixPath(get("data_dir")).parts
    if (not get("data_dir") or get("data_dir").startswith("/") or "\\" in get("data_dir") or ".." in parts or "." in parts
            or parts[:2] != UNDER or len(parts) < 3 or any(not FAMILY_KEY.fullmatch(part.replace("_", "-")) for part in parts)):
        problems.append("`data_dir` has to be a folder of its own under src/data/ (src/data/device-content)")
    api = urlsplit(get("api"))
    if not (api.scheme == "https" and api.hostname) and not (api.scheme == "http" and api.hostname in ("127.0.0.1", "localhost")):
        problems.append("`api` is not an https address")
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", get("token_env")):
        problems.append("`token_env` is not the name of an environment variable")
    if settings.get("repository") is not None and not REPOSITORY.fullmatch(get("repository")):
        problems.append("`repository` is not owner/name")
    if not FAMILY_KEY.fullmatch(family_key or ""):
        problems.append(f"the family key {family_key!r} cannot be a file name")
    return problems


# ----------------------------------------------------------------------------- git, without a working tree

class Git:
    def __init__(self, repo):
        self.repo = str(repo)

    def run(self, *args, data=None, env=None, check=True):
        done = subprocess.run(["git", "-C", self.repo, *args], input=data, capture_output=True,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})})
        if check and done.returncode:
            said = SECRET.sub("//", done.stderr.decode("utf-8", "replace").strip())
            raise GitError(f"git {args[0]}: {said[:300]}")
        return done.stdout if check else (done.returncode, done.stdout)

    def text(self, *args, **more):
        return self.run(*args, **more).decode("utf-8", "replace").strip()

    def repository(self, remote):
        """owner/name of a GitHub remote, from its address."""
        address = self.text("remote", "get-url", remote)
        m = re.search(r"github\.com[:/]+([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9._-]+?)(?:\.git)?/?$", address)
        if not m:
            raise GitError(f"the remote {remote!r} is not a github.com address; say which repository in config.yaml (publish: repository)")
        return f"{m.group(1)}/{m.group(2)}"

    def fetch(self, remote, branch):
        """The commit a branch of the remote points at now."""
        self.run("fetch", "--quiet", "--no-tags", remote, f"refs/heads/{branch}")
        return self.text("rev-parse", "--verify", "FETCH_HEAD^{commit}")

    def on_remote(self, remote, branch):
        out = self.text("ls-remote", remote, f"refs/heads/{branch}")
        return out.split()[0] if out else None

    def read(self, commit, path):
        code, _ = self.run("cat-file", "-e", f"{commit}:{path}", check=False)
        return self.run("cat-file", "blob", f"{commit}:{path}") if code == 0 else None

    def commit_file(self, parent, path, data, message):
        """A commit on `parent` whose tree is the parent's with one file put at `path`."""
        blob = self.text("hash-object", "-w", "--stdin", data=data)
        with tempfile.TemporaryDirectory() as tmp:
            index = {"GIT_INDEX_FILE": os.path.join(tmp, "index")}
            self.run("read-tree", parent, env=index)
            self.run("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=index)
            tree = self.text("write-tree", env=index)
        return self.text("commit-tree", tree, "-p", parent, data=message.encode("utf-8"))

    def changes(self, parent, commit):
        """[(status letter, path)] between two commits."""
        out = self.run("diff-tree", "-r", "--no-commit-id", "--name-status", "-z", parent, commit).decode("utf-8", "replace")
        fields = [f for f in out.split("\0") if f]
        return [(fields[i][0], fields[i + 1]) for i in range(0, len(fields) - 1, 2)]

    def push(self, remote, commit, branch):
        self.run("push", "--quiet", remote, f"{commit}:refs/heads/{branch}")


# ----------------------------------------------------------------------------- GitHub, four calls

class GitHub:
    def __init__(self, api, repository, token):
        self.base = f"{api.rstrip('/')}/repos/{repository}"
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": AGENT}

    def call(self, method, path, params=None, body=None):
        try:
            r = requests.request(method, self.base + path, params=params, json=body, headers=self.headers, timeout=30)
        except requests.RequestException as err:
            raise GitHubError(f"{method} {path}: {type(err).__name__}") from None
        if r.status_code >= 300:
            try:
                said = r.json()
                said = "; ".join([str(said.get("message") or "")] + [str(e.get("message") or e.get("code") or "") if isinstance(e, dict) else str(e)
                                                                    for e in said.get("errors") or []])
            except (ValueError, AttributeError):
                said = ""
            raise GitHubError(f"{method} {path}: HTTP {r.status_code}" + (f": {said[:300]}" if said.strip("; ") else ""))
        return r.json()

    def listed(self, path, **params):
        out = []
        for page in range(1, PAGES + 1):
            got = self.call("GET", path, {**params, "per_page": 100, "page": page})
            out += got
            if len(got) < 100:
                return out
        raise GitHubError(f"GET {path}: more than {PAGES * 100} entries")

    def pulls(self, **params):
        return self.listed("/pulls", **params)

    def open_draft(self, title, head, base, body):
        return self.call("POST", "/pulls", body={"title": title, "head": head, "base": base, "body": body, "draft": True})

    def pull(self, number):
        return self.call("GET", f"/pulls/{number}")

    def files(self, number):
        return self.listed(f"/pulls/{number}/files")


# ----------------------------------------------------------------------------- what is proposed

def _content_of(blob):
    """The content number a data file carries; None when it is not one of the lane's files."""
    try:
        data = json.loads(blob.decode("utf-8"))
    except (ValueError, AttributeError):
        return None
    return data.get("content") if isinstance(data, dict) and isinstance(data.get("content"), str) else None


def describe(state, text, path, action, template, superseded=()):
    """Title and body of the pull request. The body is a registered text (content/registry/
    pull_request.md) with fields the rules fill in; a field it names that the rules do not have is refused."""
    data = json.loads(text)
    kept = state.get("kept")
    notes = [n for n in state["notes"] if not n.startswith("on the live pages:")]     # measurements of the live site stay with the approver
    listing = lambda lines: "\n".join(f"- {line}" for line in lines) or "- —"
    fields = {
        "family": data["name"], "vendor": data["vendor"], "content": data["content"], "path": path,
        "action": {"A": "adds", "M": "replaces"}[action], "page_count": str(len(data["pages"])),
        "pages": listing(f"`{address}`: {', '.join(block['id'] for block in page['blocks'])}" for address, page in data["pages"].items()),
        "documents": listing(f"{d['title']}, revision {d['revision']}: {d['url']} (sha256 {str(d['digest'])[:12]})" for d in data["documents"]),
        "approved_by": data["approved_by"], "approved_on": data["approved_on"],
        "reviewed_by": listing(f"{task}: {who.get('provider')} / {who.get('model')}" for task, who in sorted(data["reviewed_by"].items())),
        "kept": listing(f"{a} / {b}" for a, b in (kept or {}).get("pairs", ())), "kept_by": (kept or {}).get("by", "—"),
        "notes": listing(notes), "superseded": ", ".join(f"#{n}" for n in superseded) or "—",
    }
    try:
        body = string.Template(template).substitute(fields)
    except (KeyError, ValueError) as err:
        raise ValueError(f"the registered text of the pull request names a field the rules do not have: {err}") from None
    return f"Content: {data['name']} device pages ({data['content'][:12]})", body


def propose(state, page_type, settings, repo, template, today=None, open_it=False, token=None):
    """Work out the proposal and, with open_it, push the branch and open the draft.

    Returns {"status", "problems", ...}. status:
      refused     a limit of this module would be crossed, or the gate is not clear; nothing was done
      on_base     the base branch already has this content: nothing to propose
      ready       (without open_it) what would be pushed and opened
      no_token    the draft cannot be opened without a token; nothing was pushed
      opened      the branch is pushed and the draft is open, read back and as sent
      exists      a pull request for this content is already open: nothing was done
      closed      a person closed (or merged) the pull request for this content: it is not opened again
      mismatch    the draft was opened and is not what was sent: a person looks at it now
      failed      git or GitHub refused a step; what was done up to there is in the result
    """
    out = {"status": "refused", "problems": [], "superseded": []}
    if state["blockers"]:
        out["problems"] = ["the release gate is not clear: " + state["blockers"][0]]
        return out
    family = state["family"]["key"]
    out["problems"] = settings_problems(settings, family)
    if out["problems"]:
        return out
    remote, base, prefix = settings["remote"], settings["base"], settings["branch_prefix"]
    name, text = release.data_file(state, page_type, today)
    path = f"{settings['data_dir'].rstrip('/')}/{name}"
    branch = f"{prefix}{family}-{state['content'][:12]}"
    data = text.encode("utf-8")
    git = Git(repo)
    try:
        base_sha = git.fetch(remote, base)
        there = git.read(base_sha, path)
        out.update(branch=branch, path=path, base=base_sha, bytes=len(data), action="M" if there is not None else "A")
        if there is not None and _content_of(there) == state["content"]:
            out["status"] = "on_base"
            return out
        if there is not None and _content_of(there) is None:
            out["problems"] = [f"{path} on {base} is not a data file of the content lane: it is not replaced"]
            return out
        out["title"], out["body"] = describe(state, text, path, out["action"], template)
        pushed = git.on_remote(remote, branch)
        out["pushed"] = pushed
        if not open_it:
            out["status"] = "ready"
            return out
        if not token:
            out["status"] = "no_token"
            return out
        repository = settings.get("repository") or git.repository(remote)
        hub = GitHub(settings["api"], repository, token)
        owner = repository.split("/")[0]
        mine = [p for p in hub.pulls(state="all", head=f"{owner}:{branch}") if p["head"]["ref"] == branch]
        others = sorted(p["number"] for p in hub.pulls(state="open") if p["head"]["ref"].startswith(f"{prefix}{family}-") and p["head"]["ref"] != branch)
        out["superseded"] = others
        if mine:
            pull = sorted(mine, key=lambda p: p["number"])[-1]
            out["pull_request"] = {"number": pull["number"], "url": pull["html_url"], "draft": bool(pull.get("draft"))}
            if pull["state"] != "open":
                out["status"] = "closed"
                out["problems"] = [f"pull request #{pull['number']} for this content was {'merged' if pull.get('merged_at') else 'closed'} by a person; it is not opened again"]
                return out
            out["status"] = "exists"
            out["problems"] = _read_back(hub, git, pull["number"], remote, branch, base, path, state["content"], None)
            if out["problems"]:
                out["status"] = "mismatch"
            return out
        if pushed is None:
            message = f"{out['title']}\n\nContent {state['content']}\n{'Adds' if out['action'] == 'A' else 'Replaces'} {path}, written by the content lane from the approved export.\n"
            commit = git.commit_file(base_sha, path, data, message)
            # the commit is looked at again before it leaves: one file, that file, those bytes
            if git.changes(base_sha, commit) != [(out["action"], path)] or git.read(commit, path) != data:
                out["problems"] = [f"the commit does not change {path} and nothing else: it is not pushed"]
                return out
            git.push(remote, commit, branch)
        else:
            commit = git.fetch(remote, branch)
            if _content_of(git.read(commit, path)) != state["content"]:
                out["problems"] = [f"the branch {branch} is on the remote with other content: it is left alone"]
                return out
        out["commit"] = commit
        out["title"], out["body"] = describe(state, text, path, out["action"], template, others)
        pull = hub.open_draft(out["title"], branch, base, out["body"])
        out["pull_request"] = {"number": pull["number"], "url": pull["html_url"], "draft": bool(pull.get("draft"))}
        out["problems"] = _read_back(hub, git, pull["number"], remote, branch, base, path, state["content"], commit)
        out["status"] = "mismatch" if out["problems"] else "opened"
        return out
    except (GitError, GitHubError, ValueError) as err:
        out["status"] = "failed"
        out["problems"] = [f"{type(err).__name__}: {err}"]
        return out


def _read_back(hub, git, number, remote, branch, base, path, content, commit):
    """The pull request as GitHub has it, against what was meant: a draft, from our branch into the
    base, changing the one file, and that file carrying this content."""
    problems = []
    pull = hub.pull(number)
    if pull.get("draft") is not True:
        problems.append(f"pull request #{number} is not a draft")
    if pull["state"] != "open":
        problems.append(f"pull request #{number} is {pull['state']}")
    if pull["base"]["ref"] != base:
        problems.append(f"pull request #{number} goes into {pull['base']['ref']}, not {base}")
    if pull["head"]["ref"] != branch:
        problems.append(f"pull request #{number} comes from {pull['head']['ref']}, not {branch}")
    if commit is not None and pull["head"]["sha"] != commit:
        problems.append(f"pull request #{number} is at commit {pull['head']['sha'][:12]}, not the one pushed ({commit[:12]})")
    files = sorted(f["filename"] for f in hub.files(number))
    if files != [path]:
        problems.append(f"pull request #{number} changes {', '.join(files) or 'nothing'}, not {path} alone")
    head = git.fetch(remote, branch)
    if _content_of(git.read(head, path)) != content:
        problems.append(f"the branch {branch} does not hold this content at {path}")
    return problems
