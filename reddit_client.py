"""Read-only Reddit client for a personal, self-hosted media browser.

This is the entire surface that touches the Reddit Data API. It is deliberately
small and read-only:

  * Authentication is application-only OAuth2 (grant_type=client_credentials).
    There is no user login, no password, and no refresh token, because the app
    never acts as a Reddit account. It only reads public data.

  * It calls exactly three public, read-only endpoints:
      GET /r/{subreddit}/hot         - recent posts in a subreddit I follow
      GET /r/{subreddit}/about       - public metadata (subscribers, over_18)
      GET /user/{username}/submitted - public submission history (for the
                                       "similar subreddits" suggestion feature)

  * There are NO write operations anywhere in this client. It cannot post,
    comment, vote, message, or take any moderation action.

  * Every request is rate limited (a minimum interval between calls) and the
    whole discovery pass is capped at a hard maximum number of calls, so usage
    stays far below the 100 requests/minute free tier for a single user.

Run `python reddit_client.py <subreddit>` with REDDIT_CLIENT_ID and
REDDIT_CLIENT_SECRET set to see it read a subreddit's hot listing.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

import httpx

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
OAUTH_BASE = "https://oauth.reddit.com"
USER_AGENT = "personal-reddit-reader/1.0 (single-user self-hosted browser)"


class CallBudgetExceeded(Exception):
    """Raised when a run reaches its hard per-run call ceiling."""


class RedditReadClient:
    """A polite, read-only, app-only Reddit client.

    min_interval spaces requests out; max_calls is a hard ceiling per run. Both
    exist so a single user stays comfortably under Reddit's rate limit.
    """

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        min_interval: float = 1.1,
        max_calls: int = 60,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._min_interval = min_interval
        self._max_calls = max_calls
        self._token: str | None = None
        self._token_expiry = 0.0
        self._last_call = 0.0
        self.api_calls = 0
        self._lock = asyncio.Lock()

    async def _access_token(self) -> str:
        """Fetch (and cache) an application-only bearer token."""
        now = time.monotonic()
        if self._token is not None and now < self._token_expiry:
            return self._token
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                TOKEN_URL,
                data={"grant_type": "client_credentials"},
                auth=(self._client_id, self._client_secret),
                headers={"User-Agent": USER_AGENT},
            )
        resp.raise_for_status()
        payload = resp.json()
        self._token = str(payload["access_token"])
        self._token_expiry = now + float(payload.get("expires_in", 3600)) - 60.0
        return self._token

    async def _get(self, path: str, params: dict[str, object]) -> dict:
        """One rate-limited, budgeted, authenticated GET. Read-only."""
        token = await self._access_token()
        async with self._lock:
            if self.api_calls >= self._max_calls:
                raise CallBudgetExceeded(f"hit the {self._max_calls}-call budget")
            wait = self._min_interval - (time.monotonic() - self._last_call)
            if wait > 0:
                await asyncio.sleep(wait)
            self.api_calls += 1
            self._last_call = time.monotonic()
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{OAUTH_BASE}{path}",
                    params={**params, "raw_json": 1},
                    headers={
                        "Authorization": f"Bearer {token}",
                        "User-Agent": USER_AGENT,
                    },
                )
        resp.raise_for_status()
        return resp.json()

    # --- the three read-only endpoints the app uses ------------------------

    async def subreddit_hot(self, sub: str, limit: int = 25) -> list[dict]:
        """Recent hot posts in a subreddit the user follows."""
        payload = await self._get(f"/r/{sub}/hot", {"limit": limit})
        children = (payload.get("data") or {}).get("children") or []
        return [c.get("data", {}) for c in children]

    async def subreddit_about(self, sub: str) -> dict:
        """Public subreddit metadata (subscriber count, over_18 flag)."""
        payload = await self._get(f"/r/{sub}/about", {})
        return (payload.get("data") or {}) if isinstance(payload, dict) else {}

    async def user_submitted(self, username: str, limit: int = 25) -> list[str]:
        """Subreddits a user has recently submitted to (public history)."""
        payload = await self._get(f"/user/{username}/submitted", {"limit": limit})
        children = (payload.get("data") or {}).get("children") or []
        subs: list[str] = []
        for c in children:
            sub = (c.get("data") or {}).get("subreddit")
            if sub and sub not in subs:
                subs.append(sub)
        return subs


async def _demo(sub: str) -> None:
    client_id = os.environ.get("REDDIT_CLIENT_ID", "")
    client_secret = os.environ.get("REDDIT_CLIENT_SECRET", "")
    if not (client_id and client_secret):
        print("Set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET in the environment.")
        return
    client = RedditReadClient(client_id, client_secret)
    about = await client.subreddit_about(sub)
    print(f"r/{sub}: {about.get('subscribers', '?')} subscribers, "
          f"over_18={about.get('over18')}")
    for post in await client.subreddit_hot(sub, limit=10):
        print(f"  [{post.get('score', 0):>6}] {post.get('title', '')[:80]}")
    print(f"(made {client.api_calls} read-only API calls)")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "EarthPorn"
    asyncio.run(_demo(target))
