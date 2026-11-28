"""Access requests (TDD 25): emails left on the signed-out landing page.

Not a User, not an invitation and outside every Entity. Admission is still the
OIDC allowlist; the operator reads these with `python -m accanto.access_requests`.
"""

from sqlalchemy import Column, DateTime, String, func

from accanto.models.monthly import table

access_requests = table(
    "access_request",
    # Lowercased by the API; one row per address.
    Column("email", String(320), nullable=False, unique=True),
    Column(
        "created_at", DateTime(timezone=True), server_default=func.now(), nullable=False
    ),
)
