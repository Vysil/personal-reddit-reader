# personal-reddit-reader

The read-only Reddit client for a personal, self-hosted media browser that I run
for myself. This repository contains the entire part of the project that touches
the Reddit Data API, so it shows exactly what the app does on Reddit and nothing
it does elsewhere.

## What it is

A single-user app that runs on my own server and is only reachable over my
private network. It pulls public posts from the subreddits I already follow into
one combined feed, and it suggests other subreddits I might like based on which
communities overlap. It is not a public service and has no other users.

## How it accesses the API

Authentication is application-only OAuth2 (`grant_type=client_credentials`).
There is no user login, no password, and no refresh token, because the app never
acts as a Reddit account. It only reads public data.

It calls exactly three public, read-only endpoints (see `reddit_client.py`):

| Endpoint | Why |
|---|---|
| `GET /r/{subreddit}/hot` | Show recent posts from subreddits I follow in one feed |
| `GET /r/{subreddit}/about` | Read public metadata (subscriber count, NSFW flag) to filter suggestions |
| `GET /user/{username}/submitted` | Read public submission history for a small sample of posters, to find which other image subreddits they post to (the "discover similar subreddits" feature) |

There are **no write operations anywhere**. The client cannot post, comment,
vote, send messages, or take any moderation action.

## Rate limiting

Every request is spaced by a minimum interval (default 1.1 seconds) and each
discovery pass is capped at a hard maximum number of calls (default 60). The
crawl runs at most once an hour, for one user, so usage stays well under the
free tier's 100 requests per minute. Results are cached on my server.

## Run it

```bash
pip install -r requirements.txt
export REDDIT_CLIENT_ID=...        # application-only OAuth credentials
export REDDIT_CLIENT_SECRET=...
python reddit_client.py EarthPorn
```

This reads the subreddit's public metadata and hot listing and prints it, then
reports how many read-only calls it made.

## Why not Devvit

Devvit apps run inside Reddit (installed on a subreddit, executing on Reddit's
infrastructure). This is the opposite: a standalone app on my own server that
reads public posts into its own interface, outside of Reddit. Devvit has no way
to build an external personal reader like that, which is why this needs Data API
access.
