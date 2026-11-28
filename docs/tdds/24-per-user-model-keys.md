# 24 — Per-user model keys

Status: Implemented
Updated: 2026-11-28

## Purpose and scope

Opening Accanto to other people needs cost control per person. Today one operator
OpenRouter key pays for every message to the built-in agent. An Agent model key
([CONTEXT.md](../../CONTEXT.md)) moves that cost to each User: they bring their own
OpenRouter key, or the operator provisions one with a spend limit through
OpenRouter's management API. Matt chose per-user over per-Entity, and no
operator fallback, on 2026-11-28.
Research: subscriptions cannot be used (Anthropic and OpenAI terms); OpenRouter
keeps one provider and the zero-data-retention promise.

Excluded: opening sign-up, Stripe tiers, direct OpenAI or Anthropic keys. A tier
can later call `services.agent_keys.provision` with its own limit.

## Workflows and rules

| Rule | Enforcement | Verification |
| --- | --- | --- |
| A User's turns, in any Entity, run on their key; a Proposal run on the key of the User who started it | `agent_keys.model_config` in `AgentTurns.admit` and each proposal step | Integration: the recorded key per turn |
| No operator key and no daily message cap: without a key a real model is refused with `403 model_key_required`; the stub test model needs none | `agent_keys.model_key`; `resolve_model` refuses an empty key so the provider never reads `OPENROUTER_API_KEY` from the environment | Integration: refused turn and run before a key, after revoke and after removal |
| Provisioned keys default to $10 a month (Matt, 2026-11-28); a free allowance is a provisioned key with a small one-off limit, such as `--limit-usd 1 --reset none` | `DEFAULT_LIMIT_USD`, `DEFAULT_RESET` | Integration: default limit and reset sent to OpenRouter |
| Every key is routed to ZDR endpoints (`zdr`, `data_collection: deny`) | `services.openrouter.resolve_model`, the only model factory | Unchanged |
| An own key is checked with `GET /api/v1/key` before it is stored; management keys are refused | `agent_keys.save_own` | Integration: wrong key `model_key_rejected` |
| Only a browser session sets or removes an own key; a provisioned key is changed only by the operator | `browser_only`; `model_key_provisioned` | Integration: API key 403, member 409 |
| One key per User | Unique `user_id`; provisioning refuses a User with a key | Integration: `model_key_exists` |
| A key created in OpenRouter but not stored is deleted again | `provision` | Code review |

## Data and security

- Migration `7c049`: `agent_model_key` (User, `source` own or provisioned,
  Fernet `ciphertext` under `SOURCE_SECRET_KEY`, `hint` = last four characters,
  and for provisioned keys the OpenRouter `openrouter_hash`, `limit_usd`,
  `limit_reset`). Grants in [deployment.md](../technical/deployment.md).
- The key is decrypted only to build a model or read its spend, held as
  `SecretStr`, and never returned, logged or put in an error. The PUT body is a
  `SecretStr` with no length rule, so FastAPI's 422 cannot echo it. Built models
  are cached by a SHA-256 of the key.
- `integrations/openrouter.py` logs operation, status and milliseconds only.
- Not in the agent tool catalog or MCP: no tool reads or sets a key.
- Usage is read live from OpenRouter when Settings opens; nothing is stored.
- Shared Entities: each member pays for their own turns. A member's own OpenRouter
  account settings apply to the shared Entity's data; ZDR still holds at the model
  provider.

## Verification

- `tests/integration/test_agent_keys.py`: own and provisioned keys, refusal without
  a key, revoke, and no key in any response, the database in the clear, or the logs.
- `tests/integration/test_trace_privacy.py`: canary keys through a real server and
  the fake OpenRouter (`tests/fakes/openrouter_server.py`) never reach telemetry.
