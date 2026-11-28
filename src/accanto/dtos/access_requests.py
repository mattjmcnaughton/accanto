"""Request access contract (TDD 25)."""

from typing import Annotated

from pydantic import Field, StringConstraints

from accanto.dtos.monthly import Input

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=320,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
]


class AccessRequestInput(Input):
    email: Email
    # Hidden from people; a bot that fills it in is answered but not stored.
    website: str = Field("", max_length=200)
