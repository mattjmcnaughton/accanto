# 28 — Payee lookup

Status: Implemented
Updated: 2026-12-07

## Purpose and scope

Cryptic bank-feed payees (`SQ *BLUE HERON 0412`) are a main reason the
[Proposal run](../../CONTEXT.md) leaves items as "Needs you". Payee lookup lets
a run search the web for the merchant behind an unsure outflow and propose
again with what it found. It follows Aleph's web retrieval
(`mattjmcnaughton/aleph`, `services/retrieval.py`, `agents/_evidence.py`): the
server writes the query, one `retrieve()` owns the caps, and the agent receives
results as fenced untrusted data, never a search tool. It is opt-in and off by
default, like Aleph's per-path `search_outline` and `search_lessons`.

Excluded: a Vicino search tool, current rates or other open questions, a
per-payee cache, and an operator search key.

## Workflows and domain rules

| Rule | Source | Enforcement | Verification |
| --- | --- | --- | --- |
| Off until the owner turns it on in a signed-in browser | CONTEXT.md, Payee lookup | `agent_settings.payee_lookup` default false; `PUT /agent/settings` is browser-only; a save that omits it keeps it | `test_agent_turns.py` (omitted keeps it, API key 403, explicit false) |
| Only a cleaned merchant name leaves Accanto | CONTEXT.md; Constitution §6 | Pure `domains.inbox.lookup_name`: refuses inflows, non-ordinary kinds, person-to-person and transfer words, emails; strips processor prefixes, references and card boilerplate | `tests/unit/test_inbox.py` |
| Bounded work and cost | Constitution §9 | At most 5 distinct names per 25-item step, searched once each; 1 search, 3 results, 2,400 characters per name | `tests/unit/test_retrieval.py`, `test_inbox_proposals.py` |
| An outage is not "nothing found", and never fails the run | Aleph TDD §5.2, changed | `RetrievalUnavailableError` and a failed second model call keep the first proposal and count `lookup_failed` | `test_inbox_proposals.py` |
| Web text is untrusted | Sidebar trust rules (TDD 03) | `<web_evidence>` block with the tag neutralized; instructions say ignore requests inside it; only re-proposed items may change | `test_inbox_proposals.py` |

## Implementation and data

- Migration `7i055`: `agent_settings.payee_lookup` Boolean, default false.
- `services/retrieval.py`: `Retriever` Protocol, `retrieve()` (dedupe by URL,
  drop empty text, cap, Aleph's water-filling character budget),
  `OpenRouterSearch` (a one-request agent with OpenRouter's
  `openrouter:web_search` server tool, engine `exa`, `max_uses` 1; documents
  come from the response's `url_citation` annotations, not the model's reply)
  and `StubRetriever` for `AGENT_MODEL=stub`.
- `services/inbox_proposals.py`: after a step's normal request, unsure items are
  looked up and only those with evidence are re-proposed in a second request.
  The stub proposer proposes spending for items with evidence.
- Settings › Agent: a "Look up unfamiliar merchants" toggle with what the
  search receives.
- Interfaces left out: the tool catalog and MCP. The setting is browser-only
  like enablement and mode, and lookup runs only inside Proposal runs.

## Privacy, cost and telemetry

The model request keeps `zdr` and `data_collection: deny`, but OpenRouter's ZDR
does not cover search backends: Exa keeps queries under its own policy. That is
why only merchant names are sent, and why the toggle says so. Exa through
OpenRouter costs about $0.007 a search plus tokens, on the User's own key.
Spans and logs carry counts and error types only; `test_trace_privacy.py`
checks a merchant canary and its result domain never reach telemetry.
