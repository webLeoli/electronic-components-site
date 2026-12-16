"""Content lane: the data file proposed to the site as a draft pull request.

The site is a git repository made up here, with a bare copy as its remote; GitHub is a local service
that checks every request against GitHub's own description of the API and answers about commits and
changed files from that bare repository. Real git and real HTTP; no real GitHub.

What is tested is mostly what must not happen: a second file in the commit, a push to the base
branch, a pull request that is not a draft, the same content proposed twice, a pull request a person
closed opened again, anything at all while the release gate still has something."""
import copy
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

import lanefixtures as fx
from fakeservices import FakeGitHub
from test_content_lane_review import careful, llm, make_desk                                  # noqa: F401  (llm is a fixture)
from test_content_lane_release import TWO, approve, live, record, words
from seo_agent.content_lane import __main__ as cli
from seo_agent.content_lane import pull_request, release

pytestmark = pytest.mark.skipif(shutil.which("pdftotext") is None, reason="pdftotext is not installed")

ROOT = Path(__file__).resolve().parents[1]
BODY = (ROOT / "content" / "registry" / "pull_request.md").read_text(encoding="utf-8")
PAGE_TYPE = {"name": "fpga_device", "path": "/fpga/{slug}"}
TOKEN = "ghp_made_up_for_the_test"
PATH = "src/data/device-content/acme-alpha-x.json"


def git(repo, *args, data=None):
    done = subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True, text=data is None or isinstance(data, str))
    assert done.returncode == 0, done.stderr
    return done.stdout.strip() if isinstance(done.stdout, str) else done.stdout


@pytest.fixture
def site(tmp_path, monkeypatch, cfg):
    """The site's repository: a seed with two commits' worth of files, a bare remote, a checkout."""
    (tmp_path / "gitconfig").write_text("", encoding="utf-8")
    for name, value in (("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig")), ("GIT_CONFIG_NOSYSTEM", "1"),
                        ("GIT_AUTHOR_NAME", "Content Lane"), ("GIT_AUTHOR_EMAIL", "lane@example.invalid"),
                        ("GIT_COMMITTER_NAME", "Content Lane"), ("GIT_COMMITTER_EMAIL", "lane@example.invalid")):
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    seed = tmp_path / "seed"
    (seed / "src" / "data").mkdir(parents=True)
    (seed / "src" / "data" / "stratix-v-series.json").write_text("[]\n", encoding="utf-8")
    (seed / "src" / "page.js").write_text("export default function Page() {}\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "master", str(seed)], check=True)
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "the site")
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(tmp_path / "remote.git")], check=True)
    subprocess.run(["git", "clone", "-q", str(tmp_path / "remote.git"), str(tmp_path / "work")], check=True)
    hub = FakeGitHub("acme/site", tmp_path / "remote.git", TOKEN)
    cfg["publish"] = {"remote": "origin", "base": "master", "branch_prefix": "content/", "data_dir": "src/data/device-content",
                      "api": hub.base, "token_env": "GITHUB_TOKEN", "body": str(ROOT / "content" / "registry" / "pull_request.md"),
                      "repository": "acme/site"}
    yield {"work": tmp_path / "work", "remote": tmp_path / "remote.git", "hub": hub, "settings": cfg["publish"], "seed": seed}
    hub.close()


@pytest.fixture
def shop(tmp_path, cfg, llm, site):
    """The two-device family with every step done: reviewed and approved for its content."""
    shop = make_desk(tmp_path, cfg, TWO)                         # writes config.yaml, with the publish section of `site`
    content = gate(shop)["content"]
    record(shop, content)
    approve(shop, content)
    return shop


def gate(shop):
    return release.standing(shop["family"], shop["registry"], shop["devices"], shop["sources"], live, None)


def propose(shop, site, open_it=True, token=TOKEN, settings=None, today=None):
    return pull_request.propose(gate(shop), PAGE_TYPE, settings or site["settings"], site["work"], BODY, today, open_it, token)


def branches(site):
    return sorted(line.split("refs/heads/")[1] for line in git(site["remote"], "for-each-ref", "--format=%(refname)", "refs/heads").splitlines())


def untouched(site):
    """The person's checkout is as it was: same branch, same commit, nothing staged or changed, no new branch."""
    return (git(site["work"], "status", "--porcelain") == "" and git(site["work"], "rev-parse", "--abbrev-ref", "HEAD") == "master"
            and git(site["work"], "for-each-ref", "--format=%(refname)", "refs/heads") == "refs/heads/master")


def sent(site, method):
    return [r for r in site["hub"].requests if r["method"] == method]


# ----------------------------------------------------------------------------- the proposal as it should be

def test_without_open_nothing_leaves_the_machine(shop, site):
    done = propose(shop, site, open_it=False)
    content = gate(shop)["content"]
    assert done["status"] == "ready" and done["problems"] == []
    assert (done["branch"], done["path"], done["action"]) == (f"content/acme-alpha-x-{content[:12]}", PATH, "A")
    assert done["title"] == f"Content: Alpha X device pages ({content[:12]})" and content in done["body"]
    assert branches(site) == ["master"] and site["hub"].requests == [] and untouched(site)


def test_the_draft_is_one_file_on_a_branch_of_its_own(shop, site):
    state = gate(shop)
    before = git(site["remote"], "rev-parse", "refs/heads/master")
    done = propose(shop, site)
    assert done["status"] == "opened" and done["problems"] == [] and done["superseded"] == []
    branch = f"content/acme-alpha-x-{state['content'][:12]}"
    assert branches(site) == [branch, "master"]
    # the base branch was not moved, and the new commit sits right on it
    assert git(site["remote"], "rev-parse", "refs/heads/master") == before
    assert git(site["remote"], "rev-parse", f"refs/heads/{branch}^") == before
    assert git(site["remote"], "diff", "--name-status", "master", branch) == f"A\t{PATH}"
    # the file is the export, byte for byte
    name, text = release.data_file(state, PAGE_TYPE)
    assert git(site["remote"], "cat-file", "blob", f"{branch}:{PATH}") + "\n" == text and name == "acme-alpha-x.json"
    # GitHub was asked for a draft into the base, and nothing else was asked of it
    (post,) = sent(site, "POST")
    assert post["path"] == "/repos/acme/site/pulls"
    assert post["body"] == {"title": done["title"], "head": branch, "base": "master", "body": done["body"], "draft": True}
    assert site["hub"].invalid == [] and {r["method"] for r in site["hub"].requests} == {"GET", "POST"}
    assert done["pull_request"] == {"number": 1, "url": "https://github.example/acme/site/pull/1", "draft": True}
    assert site["hub"].pulls[0]["draft"] is True and site["hub"].pulls[0]["state"] == "open"
    assert untouched(site)


def test_the_text_of_the_pull_request_says_what_a_person_needs_to_merge_it(shop, site):
    done = propose(shop, site, open_it=False)
    state = gate(shop)
    body = done["body"]
    assert f"`{PATH}`" in body and f"`{state['content']}`" in body and "A. Engineer,2026-12-20" in body
    assert "- `/fpga/axfm1`: resources, packages" in body and "- `/fpga/axfm2`: resources, packages" in body
    assert "Acme Alpha X Device Overview, revision" in body and "(sha256 " in body
    assert "content_review_a: openai / r" in body
    assert "这是草稿" in body and "$" not in body
    # what was measured on the live pages stays with the approver; the pull request is public
    measured = {**state, "notes": state["notes"] + ["on the live pages: the family's pages would have a median of 12 own words"]}
    assert "own words" not in pull_request.describe(measured, release.data_file(state, PAGE_TYPE)[1], PATH, "A", BODY)[1]


def test_a_field_the_rules_do_not_have_is_refused_in_the_registered_text(shop, site):
    done = pull_request.propose(gate(shop), PAGE_TYPE, site["settings"], site["work"], BODY + "\n$ranking_gain\n", None, True, TOKEN)
    assert done["status"] == "failed" and "names a field the rules do not have" in done["problems"][0]
    assert branches(site) == ["master"] and site["hub"].requests == []


def test_the_requests_carry_the_token_as_github_asks_and_nothing_about_the_person(shop, site, capsys):
    propose(shop, site)
    for r in site["hub"].requests:
        assert r["auth"] == f"Bearer {TOKEN}" and r["agent"] == "content-lane/0.1"
        assert r["accept"] == "application/vnd.github+json" and r["version"] == "2022-11-28"
    assert TOKEN not in json.dumps(propose(shop, site)) and TOKEN not in capsys.readouterr().out


# ----------------------------------------------------------------------------- once

def test_the_same_content_is_not_proposed_twice(shop, site):
    first = propose(shop, site)
    head = git(site["remote"], "rev-parse", f"refs/heads/{first['branch']}")
    again = propose(shop, site)
    assert again["status"] == "exists" and again["pull_request"]["number"] == 1 and again["problems"] == []
    assert len(sent(site, "POST")) == 1 and len(site["hub"].pulls) == 1
    assert git(site["remote"], "rev-parse", f"refs/heads/{first['branch']}") == head          # and nothing was pushed again


def test_a_pull_request_a_person_closed_is_not_opened_again(shop, site):
    propose(shop, site)
    site["hub"].person_closes(1)
    again = propose(shop, site)
    assert again["status"] == "closed" and "was closed by a person; it is not opened again" in again["problems"][0]
    assert len(sent(site, "POST")) == 1 and [p["state"] for p in site["hub"].pulls] == ["closed"]


def test_content_that_is_on_the_base_branch_is_not_proposed(shop, site):
    first = propose(shop, site)
    git(site["remote"], "update-ref", "refs/heads/master", f"refs/heads/{first['branch']}")       # a person merged it
    site["hub"].person_closes(1, merged=True)
    posts = len(site["hub"].requests)
    again = propose(shop, site)
    assert again["status"] == "on_base" and again["problems"] == [] and len(site["hub"].requests) == posts


def other_content(shop):
    """A word of the templates changes, and the family is reviewed and approved again."""
    template = copy.deepcopy(fx.TEMPLATE)
    template["blocks"][0]["items"][0]["p"][1]["text"] = "Read the row of the package you want to buy."
    (shop["family"] / "templates.json").write_text(json.dumps(template), encoding="utf-8")
    content = gate(shop)["content"]
    record(shop, content)
    approve(shop, content)
    return content


def test_new_content_gets_a_branch_of_its_own_and_names_what_it_replaces(shop, site):
    first = propose(shop, site)
    content = other_content(shop)
    second = propose(shop, site)
    assert second["status"] == "opened" and second["branch"] == f"content/acme-alpha-x-{content[:12]}" != first["branch"]
    assert second["superseded"] == [1] and "此前还开着的 PR:#1" in second["body"]
    # the earlier one is left for a person to close; the lane closes nothing
    assert [p["state"] for p in site["hub"].pulls] == ["open", "open"] and len(branches(site)) == 3
    # once the first is merged, the second replaces the file rather than adding it
    git(site["remote"], "update-ref", "refs/heads/master", f"refs/heads/{first['branch']}")
    site["hub"].person_closes(1, merged=True)
    third_content = other_content_again(shop)
    third = propose(shop, site)
    assert third["status"] == "opened" and third["action"] == "M" and third["branch"].endswith(third_content[:12])
    assert git(site["remote"], "diff", "--name-status", "master", third["branch"]) == f"M\t{PATH}"
    assert "(本次:replaces)" in third["body"]


def other_content_again(shop):
    template = copy.deepcopy(fx.TEMPLATE)
    template["blocks"][0]["items"][0]["p"][1]["text"] = "Read the row of the package you plan to buy."
    (shop["family"] / "templates.json").write_text(json.dumps(template), encoding="utf-8")
    content = gate(shop)["content"]
    record(shop, content)
    approve(shop, content)
    return content


# ----------------------------------------------------------------------------- one file, built on the remote's base

def test_nothing_from_the_persons_checkout_gets_into_the_commit(shop, site):
    """The checkout is behind the remote, on another branch, with changed, staged and untracked files."""
    work = site["work"]
    (site["seed"] / "src" / "new-on-master.js").write_text("// landed after the clone\n", encoding="utf-8")
    git(site["seed"], "add", "-A")
    git(site["seed"], "commit", "-q", "-m", "more of the site")
    git(site["seed"], "push", "-q", str(site["remote"]), "master")
    git(work, "checkout", "-q", "-b", "my-work")
    (work / "src" / "page.js").write_text("// half-finished\n", encoding="utf-8")
    (work / "src" / "data" / "secret-notes.json").write_text("{}", encoding="utf-8")
    (work / "src" / "data" / "device-content").mkdir()
    (work / "src" / "data" / "device-content" / "acme-alpha-x.json").write_text("{\"mine\": true}", encoding="utf-8")
    git(work, "add", "src/data/secret-notes.json")
    status = git(work, "status", "--porcelain")
    done = propose(shop, site)
    assert done["status"] == "opened"
    assert git(site["remote"], "diff", "--name-status", "master", done["branch"]) == f"A\t{PATH}"
    assert git(site["remote"], "rev-parse", f"{done['branch']}^") == git(site["remote"], "rev-parse", "master")      # the remote's master, not the stale one
    assert git(site["remote"], "ls-tree", "-r", "--name-only", done["branch"]).splitlines() == sorted(
        ["src/data/stratix-v-series.json", "src/new-on-master.js", "src/page.js", PATH])
    assert json.loads(git(site["remote"], "cat-file", "blob", f"{done['branch']}:{PATH}"))["content"] == gate(shop)["content"]
    # and the checkout is exactly as the person left it
    assert git(work, "status", "--porcelain") == status and git(work, "rev-parse", "--abbrev-ref", "HEAD") == "my-work"
    assert (work / "src" / "data" / "device-content" / "acme-alpha-x.json").read_text(encoding="utf-8") == "{\"mine\": true}"


@pytest.mark.parametrize("fault", ["a second file", "other bytes", "another path"])
def test_a_commit_that_is_not_the_one_file_is_not_pushed(shop, site, monkeypatch, fault):
    """The commit is looked at again before it leaves. Here the code that builds it is made to go wrong."""
    real = pull_request.Git.commit_file

    def faulty(self, parent, path, data, message):
        if fault == "other bytes":
            return real(self, parent, path, data.replace(b"Alpha X", b"Alpha Y"), message)
        if fault == "another path":
            return real(self, parent, "src/page.js", data, message)
        first = real(self, parent, path, data, message)
        return real(self, first, "src/page.js", b"// slipped in\n", message)          # the file, and one more change on top
    monkeypatch.setattr(pull_request.Git, "commit_file", faulty)
    done = propose(shop, site)
    assert done["status"] == "refused" and done["problems"] == [f"the commit does not change {PATH} and nothing else: it is not pushed"]
    assert branches(site) == ["master"] and sent(site, "POST") == []


def test_a_file_at_that_path_that_is_not_the_lanes_is_not_replaced(shop, site):
    (site["seed"] / "src" / "data" / "device-content").mkdir()
    (site["seed"] / "src" / "data" / "device-content" / "acme-alpha-x.json").write_text("[\"written by hand\"]\n", encoding="utf-8")
    git(site["seed"], "add", "-A")
    git(site["seed"], "commit", "-q", "-m", "a person's file")
    git(site["seed"], "push", "-q", str(site["remote"]), "master")
    done = propose(shop, site)
    assert done["status"] == "refused" and "is not a data file of the content lane: it is not replaced" in done["problems"][0]
    assert branches(site) == ["master"] and site["hub"].requests == []


def test_a_branch_of_that_name_with_other_content_is_left_alone(shop, site):
    content = gate(shop)["content"]
    branch = f"content/acme-alpha-x-{content[:12]}"
    git(site["seed"], "checkout", "-q", "-b", "elsewhere")
    (site["seed"] / "src" / "page.js").write_text("// somebody else's work\n", encoding="utf-8")
    git(site["seed"], "commit", "-q", "-am", "other work")
    git(site["seed"], "push", "-q", str(site["remote"]), f"elsewhere:refs/heads/{branch}")
    theirs = git(site["remote"], "rev-parse", f"refs/heads/{branch}")
    done = propose(shop, site)
    assert done["status"] == "refused" and "is on the remote with other content: it is left alone" in done["problems"][0]
    assert git(site["remote"], "rev-parse", f"refs/heads/{branch}") == theirs and sent(site, "POST") == []


def test_a_branch_that_appears_while_the_lane_works_is_not_overwritten(shop, site, monkeypatch):
    """Somebody pushes to the very branch name between the look and the push. The push is not forced:
    git refuses it, their commit stays, and no pull request is opened."""
    content = gate(shop)["content"]
    branch = f"content/acme-alpha-x-{content[:12]}"
    git(site["seed"], "checkout", "-q", "-b", "elsewhere")
    (site["seed"] / "src" / "page.js").write_text("// somebody else's work\n", encoding="utf-8")
    git(site["seed"], "commit", "-q", "-am", "other work")
    git(site["seed"], "push", "-q", str(site["remote"]), f"elsewhere:refs/heads/{branch}")
    theirs = git(site["remote"], "rev-parse", f"refs/heads/{branch}")
    monkeypatch.setattr(pull_request.Git, "on_remote", lambda self, remote, name: None)        # it was not there when the lane looked
    done = propose(shop, site)
    assert done["status"] == "failed" and done["problems"][0].startswith("GitError: git push")
    assert git(site["remote"], "rev-parse", f"refs/heads/{branch}") == theirs and sent(site, "POST") == []


def test_a_push_that_was_made_and_a_draft_that_failed_are_finished_by_running_again(shop, site):
    site["hub"].fail["pulls/create"] = 502
    first = propose(shop, site)
    assert first["status"] == "failed" and "HTTP 502" in first["problems"][0] and site["hub"].pulls == []
    assert first["branch"] in branches(site)                                    # the branch is there, without a pull request
    head = git(site["remote"], "rev-parse", f"refs/heads/{first['branch']}")
    again = propose(shop, site)
    assert again["status"] == "opened" and again["pull_request"]["number"] == 1
    assert git(site["remote"], "rev-parse", f"refs/heads/{first['branch']}") == head       # the same commit: not pushed a second time


# ----------------------------------------------------------------------------- read back

def test_a_pull_request_that_did_not_open_as_a_draft_is_reported(shop, site):
    site["hub"].ignore_draft = True
    done = propose(shop, site)
    assert done["status"] == "mismatch" and done["problems"] == ["pull request #1 is not a draft"]


def test_a_pull_request_that_holds_more_than_was_sent_is_reported(shop, site):
    def somebody_pushes(pull):
        seed = site["seed"]
        git(seed, "fetch", "-q", str(site["remote"]), pull["head"])
        git(seed, "checkout", "-q", "FETCH_HEAD")
        (seed / "src" / "page.js").write_text("// slipped in\n", encoding="utf-8")
        git(seed, "commit", "-q", "-am", "one more thing")
        git(seed, "push", "-q", str(site["remote"]), f"HEAD:refs/heads/{pull['head']}")
    site["hub"].on_create = somebody_pushes
    done = propose(shop, site)
    assert done["status"] == "mismatch"
    assert any("is at commit" in p and "not the one pushed" in p for p in done["problems"])
    assert any(p.endswith(f"changes {PATH}, src/page.js, not {PATH} alone") for p in done["problems"])
    # and it is reported every time anyone looks again
    again = propose(shop, site)
    assert again["status"] == "mismatch" and any("src/page.js" in p for p in again["problems"])


# ----------------------------------------------------------------------------- where it may write

def test_nothing_is_proposed_while_the_gate_has_something(shop, site):
    (shop["family"] / "approval.yaml").unlink()
    done = propose(shop, site)
    assert done["status"] == "refused" and done["problems"] == ["the release gate is not clear: G7 no person has approved this content: "
                                                                "approval.yaml with content, approved_by and approved_on"]
    assert branches(site) == ["master"] and site["hub"].requests == []


def test_without_a_token_nothing_is_pushed(shop, site):
    done = propose(shop, site, token=None)
    assert done["status"] == "no_token" and branches(site) == ["master"] and site["hub"].requests == []


def test_a_wrong_token_leaves_no_branch_behind(shop, site):
    done = propose(shop, site, token="ghp_wrong")
    assert done["status"] == "failed" and "HTTP 401: Bad credentials" in done["problems"][0] and "ghp_wrong" not in json.dumps(done)
    assert branches(site) == ["master"]


OUTSIDE = [
    ({"data_dir": "src/data"}, "`data_dir` has to be a folder of its own under src/data/"),
    ({"data_dir": "src/app/device-content"}, "`data_dir` has to be a folder of its own under src/data/"),
    ({"data_dir": "src/data/../app"}, "`data_dir` has to be a folder of its own under src/data/"),
    ({"data_dir": "/src/data/device-content"}, "`data_dir` has to be a folder of its own under src/data/"),
    ({"data_dir": "src/data/device content"}, "`data_dir` has to be a folder of its own under src/data/"),
    ({"data_dir": ""}, "`data_dir` has to be a folder of its own under src/data/"),
    ({"branch_prefix": ""}, "`branch_prefix` has to be a word and a slash"),
    ({"branch_prefix": "content"}, "`branch_prefix` has to be a word and a slash"),
    ({"branch_prefix": "release/", "base": "release/live"}, "`base` lies under `branch_prefix`"),
    ({"base": ""}, "`base` is not a branch name"),
    ({"base": "master --force"}, "`base` is not a branch name"),
    ({"remote": "--upload-pack=x"}, "`remote` is not the name of a git remote"),
    ({"api": "http://api.github.com"}, "`api` is not an https address"),
    ({"api": "file:///etc"}, "`api` is not an https address"),
    ({"token_env": "ghp_typed_in_here"}, "`token_env` is not the name of an environment variable"),
    ({"repository": "acme"}, "`repository` is not owner/name"),
]


@pytest.mark.parametrize("change, why", OUTSIDE, ids=[f"{list(c.items())[0][0]}={list(c.items())[0][1]!r}" for c, _ in OUTSIDE])
def test_settings_that_would_let_it_write_elsewhere_are_refused(shop, site, change, why):
    done = propose(shop, site, settings={**site["settings"], **change})
    assert done["status"] == "refused" and any(p.startswith(why) for p in done["problems"]), done["problems"]
    assert branches(site) == ["master"] and site["hub"].requests == [] and untouched(site)


@pytest.mark.parametrize("key", ["../etc", "Acme", "acme/alpha", "", "acme alpha"])
def test_a_family_key_that_is_not_a_file_name_is_refused(key):
    assert pull_request.settings_problems({"remote": "origin", "base": "master", "branch_prefix": "content/", "data_dir": "src/data/device-content",
                                           "api": "https://api.github.com", "token_env": "GITHUB_TOKEN"}, key) == [
        f"the family key {key!r} cannot be a file name"]


def test_the_settings_of_this_repository_are_within_the_limits():
    settings = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["publish"]
    assert pull_request.settings_problems(settings, "altera-cyclone-v-e") == []
    assert (ROOT / settings["body"]).is_file() and settings["base"] == "master" and settings["data_dir"] == "src/data/device-content"


def test_the_repository_is_read_from_a_github_address(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for address, want in (("https://github.com/acme/site", "acme/site"), ("https://github.com/acme/site.git", "acme/site"),
                          ("git@github.com:acme/my.site.git", "acme/my.site"), ("ssh://git@github.com/acme/site.git", "acme/site"),
                          ("https://someone:secret@github.com/acme/site.git", "acme/site")):
        subprocess.run(["git", "-C", str(tmp_path), "remote", "remove", "origin"], capture_output=True)
        git(tmp_path, "remote", "add", "origin", address)
        assert pull_request.Git(tmp_path).repository("origin") == want
    git(tmp_path, "remote", "set-url", "origin", "https://gitlab.com/acme/site.git")
    with pytest.raises(pull_request.GitError):
        pull_request.Git(tmp_path).repository("origin")


def test_an_address_with_a_password_in_it_is_not_repeated_in_an_error(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    git(tmp_path, "remote", "add", "origin", "https://someone:hunter2@127.0.0.1:9/acme/site.git")
    with pytest.raises(pull_request.GitError) as err:
        pull_request.Git(tmp_path).fetch("origin", "master")
    assert "hunter2" not in str(err.value)
    # git of this version takes the password out itself; the lane does not rely on that
    with pytest.raises(pull_request.GitError) as err:
        pull_request.Git(tmp_path).run("show-ref", "--verify", "https://someone:hunter2@host.example/acme/site.git")
    assert "hunter2" not in str(err.value) and "host.example/acme/site.git" in str(err.value)


# ----------------------------------------------------------------------------- the command

def test_the_pr_command(shop, site, capsys, monkeypatch):
    monkeypatch.setattr(cli, "live_words", lambda slugs, config: ({slug: words(slug) for slug in slugs}, None))
    run = lambda *args: shop["run"]("pr", str(shop["family"]), "--repo", str(site["work"]), *args)
    content = gate(shop)["content"]
    assert run() == 0
    out = capsys.readouterr().out
    assert f"proposal: branch content/acme-alpha-x-{content[:12]} on origin/master at " in out
    assert f"adds {PATH} (" in out and "ready. Nothing was pushed" in out and branches(site) == ["master"]
    monkeypatch.delenv("GITHUB_TOKEN")
    assert run("--open") == 2
    assert "the draft cannot be opened: set GITHUB_TOKEN. Nothing was pushed." in capsys.readouterr().out and branches(site) == ["master"]
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    assert run("--open") == 0
    out = capsys.readouterr().out
    assert "pull request #1 (draft): https://github.example/acme/site/pull/1" in out and "opened as a draft and read back" in out
    assert TOKEN not in out and site["hub"].invalid == []
    assert run("--open") == 0 and "already open. Nothing was done." in capsys.readouterr().out
    # with something in the way, nothing is proposed
    (shop["family"] / "review.json").unlink()
    assert run("--open") == 1
    out = capsys.readouterr().out
    assert "G6 no review on record" in out and "nothing was proposed." in out and len(site["hub"].pulls) == 1


def test_cyclone_v_e_cannot_be_proposed_yet(tmp_path, site):
    """The committed family, through the same code: the gate has something, so nothing leaves."""
    if not (ROOT / "data" / "sources" / "CV-51001").exists():
        pytest.skip("the manufacturer's documents are not in the repository")
    page_types = yaml.safe_load((ROOT / "content" / "registry" / "page_types.yaml").read_text(encoding="utf-8"))["page_types"]
    page_type = next(p for p in page_types if p["name"] == "fpga_device")
    state = release.standing(ROOT / "content" / "families" / "altera-cyclone-v-e", ROOT / "content" / "registry" / "sources.yaml",
                             ROOT.parent / "src" / "data" / "fpga-base-devices.js", ROOT / "data" / "sources", page_type=page_type)
    done = pull_request.propose(state, page_type, site["settings"], site["work"], BODY, None, True, TOKEN)
    assert done["status"] == "refused" and done["problems"][0].startswith("the release gate is not clear: G1 CV-51001")
    assert branches(site) == ["master"] and site["hub"].requests == []
