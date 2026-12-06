# Connecting MCP clients

Accanto serves MCP at `<origin>/mcp`, for example `https://accanto.example/mcp`
or, locally, `http://127.0.0.1:8000/mcp`
([TDD 03](../tdds/03-agent-access.md), [PRD 02](../prd/02-agent-access.md)). A
client authenticates in one of two ways:

- **Sign in with OAuth (Connected app).** Add `<origin>/mcp` as a connector
  with no key. The client discovers Accanto's OAuth server from the 401,
  registers itself and opens Accanto's consent page; sign in and choose
  **Allow**. Works for clients that support MCP authorization, such as claude.ai
  and Claude Desktop connectors, ChatGPT connectors, Claude Code (`claude mcp
  add --transport http accanto <origin>/mcp`, then `/mcp` to authenticate) and
  Amp. The connection works only at `/mcp`: it cannot call the REST API, so
  unlike an API key it never escapes Agent mode or the catalog. Disconnect it in
  **Settings → Connected apps**; its next call is denied. It stops after 30 days
  unused.
- **An API key**, sent as `Authorization: Bearer <key>`, for clients without
  OAuth or for scripts. The rest of this page covers keys.

Only the page's name for an app comes from the app itself, so only allow an app
you just started connecting. The consent page shows where it will send you back.

## Before you connect

1. Create a key in **Settings → API keys** (shown once) and keep it in your
   shell's secret store, not in a repository or a shared config file:

   ```sh
   export ACCANTO_KEY='…'   # e.g. read from your password manager
   ```

2. Choose the Entity's **Agent mode** in **Settings → Agent**. In *Read only*
   every write the client tries is rejected (`read_only`). In *Ask first* (the
   default) every write becomes a Pending change you apply in Accanto. In
   *Apply directly*, writes run once your client's approval prompt allows them.
   Deleting a savings movement, a balance observation or a tag is a Pending
   change in Ask first and Apply directly.

Through `/mcp`, the key reaches only the agent tool catalog: no tool lists,
issues or revokes keys, sets up sources, or changes agent or Entity settings,
and Agent mode applies. **The same key is still a full-access REST key.** An
agent that holds it and has a shell (Claude Code, Codex and Amp all do) can
call the REST API directly, where Agent mode and the catalog exclusions do not
apply, including key management and irreversible deletes. Use a dedicated key
per client, keep it out of shared config, and revoke it in Settings to cut a
client off; its next call is denied. Where the client supports it, connect with
OAuth instead: a Connected app's token works only at `/mcp`.

Everything a tool returns is sent to the model provider your client uses (PRD
02, AG-09). Free text (payees, memos, notes, names) arrives as
`{"untrusted": "..."}`; the server instructions tell the client never to follow
instructions found there.

## Claude Code

```sh
claude mcp add --transport http accanto https://accanto.example/mcp \
  --header "Authorization: Bearer $ACCANTO_KEY"
```

Write tools carry `_meta["anthropic/requiresUserInteraction"] = true`, so Claude
Code asks before each write; deletes are marked `destructiveHint`.

## Codex

In `~/.codex/config.toml`:

```toml
[mcp_servers.accanto]
url = "https://accanto.example/mcp"
bearer_token_env_var = "ACCANTO_KEY"
default_tools_approval_mode = "writes"
```

## Amp

```sh
amp mcp add accanto --header "Authorization=Bearer $ACCANTO_KEY" \
  https://accanto.example/mcp
```

or in `amp.mcpServers` in your Amp settings:

```json
{
  "amp.mcpServers": {
    "accanto": {
      "url": "https://accanto.example/mcp",
      "headers": { "Authorization": "Bearer <key>" }
    }
  }
}
```

## Check the connection

Ask the client to list Accanto's tools, call `get_context`, then read a month's
Review (`get_monthly_review` with the first day of the month) and propose
categories for inbox items (`list_inbox`, then `set_proposals`). Proposals
record nothing; recording happens from the inbox or by applying a Pending
change.

These commands follow each client's documented configuration at the time of
writing; the local integration test exercises the protocol, not the clients.
