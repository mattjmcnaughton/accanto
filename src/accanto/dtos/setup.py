from pydantic import BaseModel


class SetupResult(BaseModel):
    """Which first steps an Entity has taken, for Home's setup checklist."""

    transactions_connected: bool
    balances_added: bool
    plan_created: bool
    inbox_waiting: int
    inbox_sorted: bool
    assistant_enabled: bool
