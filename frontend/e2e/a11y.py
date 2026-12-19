"""Shared axe-core check for browser tests (US-50).

Injects the pinned axe-core from node_modules and fails on any serious or
critical WCAG 2.1 A/AA violation (colour contrast is a serious rule).
"""
from __future__ import annotations

from pathlib import Path

from playwright.sync_api import Page

AXE_JS = Path(__file__).resolve().parents[1] / "node_modules" / "axe-core" / "axe.min.js"
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]


def assert_accessible(page: Page, label: str) -> None:
    if not AXE_JS.exists():
        raise AssertionError(f"{AXE_JS} is missing; run npm install in frontend/")
    # Entrance animations fade content in; measuring contrast mid-fade gives
    # false failures, so wait for every finite animation to finish first.
    page.evaluate(
        """() => Promise.all(document.getAnimations()
            .filter((a) => a.effect && a.effect.getComputedTiming().iterations !== Infinity)
            .map((a) => a.finished.catch(() => null)))"""
    )
    page.add_script_tag(path=str(AXE_JS))
    result = page.evaluate(
        """async (tags) => await window.axe.run(document, {
            runOnly: { type: "tag", values: tags },
            resultTypes: ["violations"],
        })""",
        TAGS,
    )
    bad = [v for v in result["violations"] if v.get("impact") in ("serious", "critical")]
    if bad:
        lines = [f"{label}: {len(bad)} serious/critical accessibility issue(s)"]
        for v in bad:
            lines.append(f"- [{v['impact']}] {v['id']}: {v['help']}")
            for node in v["nodes"][:5]:
                lines.append(f"    {' '.join(node['target'])}: {node.get('failureSummary', '').splitlines()[-1:]}")
        raise AssertionError("\n".join(lines))
