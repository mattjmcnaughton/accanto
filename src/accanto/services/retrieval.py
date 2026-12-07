"""Web retrieval for Payee lookup (TDD 28), after aleph's services/retrieval.py.

Three things live here, as in aleph: the `Retriever` Protocol every provider
implements, `retrieve()` (the single entry point that owns every invariant the
retrieved text must satisfy, so a second provider cannot ship without them),
and the two implementations: `OpenRouterSearch` (live) and `StubRetriever`
(tests, AGENT_MODEL=stub).

Changed for Accanto: there is no operator EXA_API_KEY. `OpenRouterSearch` runs
OpenRouter's web search server tool with the engine pinned to Exa, so the
search bills to the calling User's own or provisioned OpenRouter key like the
rest of the agent. The server writes the query: it is only ever the merchant
name `domains.inbox.lookup_name` cleaned from one payee. Agents never get a
search tool; they receive the documents as plain data in a fenced, untrusted
block (agents/inbox_proposer.py).
"""

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Protocol
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic_ai.models import Model

# A merchant needs a small reference set, not a survey (aleph uses 4 for lessons).
MAX_DOCUMENTS = 3
TEXT_BUDGET_CHARS = 2_400


class RetrievalUnavailableError(RuntimeError):
    """A Retriever could not search. Callers keep the proposal they already
    have instead of treating the outage as an empty result."""


@dataclass(frozen=True)
class RetrievedDocument:
    url: str
    title: str
    text: str

    @property
    def domain(self) -> str:
        return (urlsplit(self.url).hostname or "").removeprefix("www.")


class Retriever(Protocol):
    async def search(self, query: str) -> list[RetrievedDocument]:
        """Whatever the query finds: no filtering, no cap (retrieve() owns those)."""
        ...


async def retrieve(
    retriever: Retriever,
    query: str,
    *,
    max_documents: int = MAX_DOCUMENTS,
    text_budget_chars: int = TEXT_BUDGET_CHARS,
) -> list[RetrievedDocument]:
    """search -> dedupe by URL -> drop empty text -> cap -> character budget.

    Raises RetrievalUnavailableError unchanged: an outage is not "nothing found".
    """
    documents = await retriever.search(query)
    seen: set[str] = set()
    kept = []
    for document in documents:
        if document.url in seen or not document.text.strip():
            continue
        seen.add(document.url)
        kept.append(document)
    budgeted = _apply_text_budget(kept[:max_documents], text_budget_chars)
    return [document for document in budgeted if document.text]


def _apply_text_budget(
    documents: "Sequence[RetrievedDocument]", text_budget_chars: int
) -> list[RetrievedDocument]:
    """Max-min fair shares (aleph's water filling): shortest text first, each
    takes min(its length, remaining // remaining count), so the total never
    exceeds the budget and short documents leave their unused share to the
    rest. Truncation is a prefix; the original order is kept."""
    order = sorted(range(len(documents)), key=lambda i: len(documents[i].text))
    remaining, count = text_budget_chars, len(documents)
    allocation: dict[int, int] = {}
    for index in order:
        take = min(len(documents[index].text), remaining // count)
        allocation[index] = take
        remaining -= take
        count -= 1
    return [
        replace(document, text=document.text[: allocation[index]])
        for index, document in enumerate(documents)
    ]


# The live adapter ---------------------------------------------------------------

_SEARCH_INSTRUCTIONS = """\
Search the web exactly once for the text you are given, as written, then reply \
with the single word done. Do not search for anything else."""


class OpenRouterSearch:
    """One Exa search through OpenRouter's web search server tool, billed to
    the model's key. The model only relays the query; the results are read
    from the response's url_citation annotations, not from its reply."""

    def __init__(self, model: "Model"):
        self.model = model

    async def search(self, query: str) -> list[RetrievedDocument]:
        from pydantic_ai import Agent
        from pydantic_ai.capabilities import NativeTool
        from pydantic_ai.messages import ModelResponse
        from pydantic_ai.native_tools import WebSearchTool
        from pydantic_ai.usage import UsageLimits

        tool = WebSearchTool(
            max_uses=1,
            provider_settings={
                "openrouter": {
                    "engine": "exa",
                    "max_results": MAX_DOCUMENTS,
                    "max_characters": TEXT_BUDGET_CHARS // MAX_DOCUMENTS,
                }
            },
        )
        try:
            agent = Agent(
                instructions=_SEARCH_INSTRUCTIONS, capabilities=[NativeTool(tool)]
            )
            result = await agent.run(
                query, model=self.model, usage_limits=UsageLimits(request_limit=2)
            )
        except Exception as error:
            raise RetrievalUnavailableError(type(error).__name__) from None
        documents = []
        for message in result.all_messages():
            if not isinstance(message, ModelResponse):
                continue
            for annotation in (message.provider_details or {}).get("annotations", []):
                citation = annotation.get("url_citation") or {}
                if citation.get("url"):
                    documents.append(
                        RetrievedDocument(
                            url=str(citation["url"])[:2048],
                            title=str(citation.get("title") or "")[:300],
                            text=str(citation.get("content") or ""),
                        )
                    )
        return documents


class StubRetriever:
    """Deterministic results derived only from the query (AGENT_MODEL=stub).
    A query containing "Offline" raises, to exercise the outage path."""

    def __init__(self):
        self.queries: list[str] = []

    async def search(self, query: str) -> list[RetrievedDocument]:
        self.queries.append(query)
        if "Offline" in query:
            raise RetrievalUnavailableError("stub")
        slug = "-".join(query.lower().split())
        url = f"https://{slug}.example.test/"
        return [
            RetrievedDocument(url, query, f"{query} is a sample shop (stub search)."),
            RetrievedDocument(url, query, "A duplicate result."),
        ]
