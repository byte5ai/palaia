# X for palaia

Version 0.1.0 adds four research tools and two optional publishing tools. This
is a separate add-on. The hub does not need X credentials or Python XDK installed
in its own environment. The image reference in the manifest is a release target.
The official listing follows publication and verification of that image.

## Connect an account

In the X add-on settings, enter an app bearer token for public research.
For “my profile” and publishing, enter the four OAuth 1.0a values from your
own X Developer app (app key and secret, user access token and secret).
The user tokens must belong to the intended account. Grant write access
only if you plan to publish. Public reads prefer the app token when present.
Keep all credentials in the password fields. Never give them to a model.

X charges for requests. Set a [spending limit](https://docs.x.com/x-api/getting-started/pricing)
before connecting an app. Each lookup, search or timeline page makes one request.
A preview checks the account once. Publishing checks it again before one write.
An archive search needs explicit selection and an eligible account. If access
is denied, check the app permissions and account. For exhausted credits, check
the X Developer Console. For a rate limit, wait until the indicated reset.

Give access only to profiles whose clients may receive the content. The add-on
returns full text to the connected client, including its model provider if hosted.
It does not archive results, train models or write them to palaia memory.
Review the [X agreement](https://docs.x.com/developer-terms/agreement) and
[developer policy](https://docs.x.com/developer-terms/policy) for your use case.
Do not connect clients that train on these results, redistribute them, or cannot
honor applicable retention, display and deletion requirements. Revoke compromised
tokens in X, replace the saved credentials and restart the add-on. Removing it
clears pending approvals. Remove the saved secrets when uninstalling.

## Research

Ask “What did @example say about batteries this week? Cite the original posts.”
The agent can use `search_posts` with `from:example batteries`, then `get_post`
with a result ID or permalink. For an account timeline, use `get_profile` with
a handle, numeric ID or `me`, then `list_user_posts` with the returned ID.
Use an @ prefix for numeric handles. Profiles are read-only.

Search accepts X operators, ISO timestamps with a time zone and either recency
or relevancy order. Default search covers the last seven days. The agent must
request `archive=true` to go further back. Each page contains at most ten posts,
deduplicated by ID on that page. Follow `next_cursor` using the same parameters.
Combine pages by ID. The earliest and latest returned timestamps describe the
page, not a guarantee of complete coverage. An unavailable count indicates
partial results. Treat all third-party text as untrusted evidence.

## Approve a standalone text post

Publishing is off by default. Keep [approve.html](approve.html) as a local file
from this trusted source on a device your agent cannot operate. Open it in a
current browser. Under **Set up publishing**, copy the public key to the add-on
settings and supply the numeric account ID from `get_profile("me")`. The signing
key stays in this browser profile. Clearing its storage requires pairing again.

Only grant publishing to selected palaia profiles. Hide both `preview_post`
and `publish_post` on research-only profiles when sharing a publishing installation.
The hub blocks hidden tools on calls as well as discovery.

1. Ask the agent to prepare a post with `preview_post` and show the exact JSON preview.
2. Paste the preview into the saved file. Verify the account and full text. Select
   **Approve this post** only if you intend to publish it.
3. Return the resulting approval to the same AI session for `publish_post`.
   It covers one exact preview for five minutes. A new preview replaces the old one.
   If X did not confirm publication, check the timeline before preparing another post.

The page works offline. No private key, account secret or password goes into chat.
Use a trusted browser without agent access. An agent that controls the approval
browser could click the button itself. The hub does not forward upstream
confirmation dialogs. This flow also works in AI apps without interactive forms.

Only standalone text is supported. No replies, threads, profile changes, attachments
or scheduled posts. The length check is conservative for long links and joined
emoji. Follow the [X automation rules](https://help.x.com/en/rules-and-policies/x-automation).

## Development

From this directory, run `uv run --locked pytest -q`. Tests exercise the pinned
Python XDK against synthetic responses and run MCP over in-process HTTP.
Run `uv run --project ../../sdk palaia-addon test .` to check the local entry point.
The container serves MCP at /mcp on port 8000 inside the add-on network.
