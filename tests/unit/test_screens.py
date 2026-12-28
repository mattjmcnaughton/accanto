"""Every screen the frontend routes can file a bug report and send screen timing."""

import re
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from accanto.dtos.bug_reports import ReportContext
from accanto.routers.browser_auth import ScreenTiming

WORKSPACE = (
    Path(__file__).parents[2]
    / "src/accanto/web/frontend/src/features/workspace/Workspace.tsx"
)


def routed_screens() -> list[str]:
    block = re.search(
        r"export const SCREENS = \[(.*?)\] as const", WORKSPACE.read_text(), re.S
    )
    assert block, "SCREENS not found in Workspace.tsx"
    return re.findall(r'"([a-z]+)"', block.group(1))


def accepted(model: type[BaseModel], field: str) -> set[str]:
    adapter = TypeAdapter(model.model_fields[field].annotation)
    return set(adapter.json_schema()["enum"])


def test_screen_lists_match_routed_screens():
    screens = routed_screens()
    assert "system" in screens and "wishlist" in screens
    assert accepted(ReportContext, "screen") == set(screens)
    assert accepted(ScreenTiming, "screen") == set(screens)
