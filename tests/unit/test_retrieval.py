"""retrieve() owns the Payee lookup invariants for every Retriever (TDD 28)."""

import asyncio

import pytest

from accanto.services.retrieval import (
    RetrievalUnavailableError,
    RetrievedDocument,
    retrieve,
)


class Fixed:
    def __init__(self, documents=None, error=None):
        self.documents, self.error = documents or [], error

    async def search(self, query):
        if self.error:
            raise self.error
        return list(self.documents)


def doc(url, text):
    return RetrievedDocument(url=url, title="Sample", text=text)


def test_retrieve_dedupes_drops_empty_caps_and_budgets_fairly():
    documents = [
        doc("https://a.example.test/", "a" * 50),
        doc("https://a.example.test/", "duplicate"),
        doc("https://empty.example.test/", "   "),
        doc("https://b.example.test/", "b" * 10),
        doc("https://c.example.test/", "c" * 500),
        doc("https://d.example.test/", "beyond the cap"),
    ]
    kept = asyncio.run(
        retrieve(Fixed(documents), "q", max_documents=3, text_budget_chars=100)
    )
    # Original order; b keeps its 10, a its 45 share and c takes the 45 left.
    assert [(d.url, len(d.text)) for d in kept] == [
        ("https://a.example.test/", 45),
        ("https://b.example.test/", 10),
        ("https://c.example.test/", 45),
    ]
    assert kept[0].text == "a" * 45


def test_retrieve_drops_documents_the_budget_cannot_reach():
    documents = [doc(f"https://{n}.example.test/", "x" * 5) for n in range(3)]
    kept = asyncio.run(retrieve(Fixed(documents), "q", text_budget_chars=2))
    assert sum(len(d.text) for d in kept) <= 2
    assert all(d.text for d in kept)


def test_an_outage_is_not_an_empty_result():
    with pytest.raises(RetrievalUnavailableError):
        asyncio.run(retrieve(Fixed(error=RetrievalUnavailableError("down")), "q"))


def test_domain_drops_www():
    assert doc("https://www.sample.example.test/x", "t").domain == "sample.example.test"
