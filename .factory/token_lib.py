# Generated from `tl-product-ideas` (.factory/token_lib.py), do not edit here.
"""Short-lived tokens of the two GitHub Apps (ADR-034, docs/v3/way-of-working.md section 4).

A token is made for one repository and lives an hour. `trislab-factory` gets write access to contents, pull requests and
issues; `--workflows` adds the workflow files, and is refused in the headquarters, so the app cannot switch the alarm off
(quality-gates.md section 4). The verifier's token is made only by `factory verify`, after its session has ended: `token`
refuses it, and so does the guard hook. No function here prints a key or a token, and an error never holds a part of one.
"""
import base64
import json
import urllib.error
import urllib.request

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

import github_lib as G

API = "https://api.github.com"
FACTORY, VERIFIER = "trislab-factory", "trislab-verifier"
PERMISSIONS = {
    FACTORY: {"contents": "write", "pull_requests": "write", "issues": "write"},
    VERIFIER: {"statuses": "write", "pull_requests": "write", "contents": "write", "checks": "read"},
}


class TokenError(RuntimeError):
    pass


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def app_jwt(app_id, pem, now):
    """The app's own token, for ten minutes at most; the clock may be a minute off, so it starts a minute early."""
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps({"iat": int(now) - 60, "exp": int(now) + 9 * 60, "iss": str(app_id)}).encode())
    try:
        key = serialization.load_pem_private_key(pem.encode("ascii"), password=None)
        sign = key.sign(f"{head}.{body}".encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
    except (ValueError, TypeError):
        raise TokenError("the stored key cannot sign: store the app's key again with `factory key store`") from None
    return f"{head}.{body}.{_b64(sign)}"


def _request(method, url, headers, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise TokenError(f"GitHub refused: HTTP {e.code}") from None  # never the body: it can name a token
    except (urllib.error.URLError, OSError, ValueError):
        raise TokenError("GitHub did not answer") from None


def refusal(app, repo, conf, workflows=False, internal=False):
    """Why a token may not be made, or None."""
    if app == VERIFIER and not internal:
        return "the verifier's token is made only by `factory verify`, after its session has ended"
    if workflows and (app != FACTORY or repo == conf["headquarters"]):
        return f"no token with workflow rights for {repo}: a person's account changes its workflow files"
    return None


def mint(app, repo, conf, find_key, now, workflows=False, internal=False, request=_request):
    """A token of `app` for one repository: (token, expires_at). `find_key` is key_lib.read."""
    why = refusal(app, repo, conf, workflows, internal)
    if why:
        raise TokenError(why)
    got = find_key(app)
    if not got:
        raise TokenError(f"there is no key of {app}: `factory key store {app} <file.pem>`")
    head = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
            "Authorization": f"Bearer {app_jwt(conf['apps'][app], got[0], now)}"}
    found = request("GET", f"{API}/repos/{G.ORG}/{repo}/installation", head)
    if not found.get("id"):
        raise TokenError(f"{app} is not installed on {repo}")
    permissions = dict(PERMISSIONS[app], **({"workflows": "write"} if workflows else {}))
    made = request("POST", f"{API}/app/installations/{found['id']}/access_tokens", head,
                   {"repositories": [repo], "permissions": permissions})
    if not made.get("token"):
        raise TokenError(f"GitHub gave no token for {app}")
    return made["token"], made.get("expires_at", "")
