"""Self-contained SVG and Shields.io endpoint badge generator for GitHub READMEs."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from boycott_claude.models import RepoReport

# Approximate character widths in px for Verdana / DejaVu Sans at 11px (Shields-compatible)
_NARROW_CHARS = set("ijlI1!.,:;|' ")
_WIDE_CHARS = set("mwMW@#%&")
_UPPER_WIDE_CHARS = set("ABCDEFGHKNOPQRSTUVXYZ")


def _estimate_text_width(text: str, *, font_size: float = 11.0, bold: bool = False, letter_spacing: float = 0.0) -> int:
    scale = font_size / 11.0
    weight_mul = 1.09 if bold else 1.0
    total = 0.0
    for ch in text:
        if ch in _NARROW_CHARS:
            w = 3.8
        elif ch in _WIDE_CHARS:
            w = 9.4
        elif ch in _UPPER_WIDE_CHARS:
            w = 7.4
        elif ch.isdigit():
            w = 6.7
        elif ch in "-/·()":
            w = 4.6
        else:
            w = 6.3
        total += w * scale * weight_mul
    if len(text) > 1 and letter_spacing > 0:
        total += (len(text) - 1) * letter_spacing
    return int(round(total))


def _icon_svg(icon: str | None, *, x: float, y: float, size: float) -> str:
    if icon == "slash-box":
        return (
            f'<g transform="translate({x:.1f},{y:.1f})" fill="none" stroke="#ffffff" stroke-width="1.4">'
            f'<rect x="0.7" y="0.7" width="{size - 1.4:.1f}" height="{size - 1.4:.1f}" rx="1.2"/>'
            f'<line x1="2.4" y1="{size - 2.4:.1f}" x2="{size - 2.4:.1f}" y2="2.4"/>'
            f"</g>"
        )
    if icon == "open-weights":
        # Minimalist open circle / unlocked weights emblem
        r = (size - 2.2) / 2.0
        cx = size / 2.0
        cy = size / 2.0
        return (
            f'<g transform="translate({x:.1f},{y:.1f})" fill="none" stroke="#ffffff" stroke-width="1.4">'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="1.4" fill="#ffffff" stroke="none"/>'
            f"</g>"
        )
    return ""


def render_flat_badge_svg(
    label: str,
    message: str,
    *,
    label_color: str = "#171717",
    message_color: str = "#059669",
    icon: str | None = "slash-box",
    large: bool = False,
) -> str:
    """
    Render a crisp, self-contained GitHub-README-compatible SVG badge.

    Standard (`large=False`) uses 20px height matching Shields.io flat badges.
    Large (`large=True`) uses 28px uppercase `for-the-badge` styling.
    """
    if large:
        lbl = label.upper()
        msg = message.upper()
        height = 28
        font_size = 10.0
        letter_spacing = 0.8
        pad = 12
        icon_size = 12.0 if icon else 0.0
        icon_gap = 6 if icon else 0
        lbl_text_w = _estimate_text_width(lbl, font_size=font_size, bold=False, letter_spacing=letter_spacing)
        msg_text_w = _estimate_text_width(msg, font_size=font_size, bold=True, letter_spacing=letter_spacing)
        left_w = pad + (int(icon_size) + icon_gap if icon else 0) + lbl_text_w + pad
        right_w = pad + msg_text_w + pad
        total_w = left_w + right_w
        icon_el = _icon_svg(icon, x=pad - 2, y=(height - icon_size) / 2.0, size=icon_size)
        lbl_cx = (pad + (icon_size + icon_gap if icon else 0)) + (lbl_text_w / 2.0)
        msg_cx = left_w + (right_w / 2.0)
        title = html.escape(f"{label}: {message}")
        lbl_esc = html.escape(lbl)
        msg_esc = html.escape(msg)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{height}" role="img" aria-label="{title}">'
            f"<title>{title}</title>"
            f'<clipPath id="r"><rect width="{total_w}" height="{height}" rx="3" fill="#fff"/></clipPath>'
            f'<g clip-path="url(#r)">'
            f'<rect width="{left_w}" height="{height}" fill="{label_color}"/>'
            f'<rect x="{left_w}" width="{right_w}" height="{height}" fill="{message_color}"/>'
            f"</g>"
            f"{icon_el}"
            f'<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" '
            f'text-rendering="geometricPrecision" font-size="10" letter-spacing="0.8">'
            f'<text x="{lbl_cx:.1f}" y="17.5" fill="#e5e5e5">{lbl_esc}</text>'
            f'<text x="{msg_cx:.1f}" y="17.5" font-weight="700" fill="#ffffff">{msg_esc}</text>'
            f"</g></svg>"
        )

    height = 20
    font_size = 11.0
    pad = 8
    icon_size = 10.0 if icon else 0.0
    icon_gap = 5 if icon else 0
    lbl_text_w = _estimate_text_width(label, font_size=font_size, bold=False)
    msg_text_w = _estimate_text_width(message, font_size=font_size, bold=False)
    left_w = pad + (int(icon_size) + icon_gap if icon else 0) + lbl_text_w + pad
    right_w = pad + msg_text_w + pad
    total_w = left_w + right_w
    icon_el = _icon_svg(icon, x=pad - 1, y=(height - icon_size) / 2.0, size=icon_size)
    lbl_cx = (pad + (icon_size + icon_gap if icon else 0)) + (lbl_text_w / 2.0)
    msg_cx = left_w + (right_w / 2.0)
    title = html.escape(f"{label}: {message}")
    lbl_esc = html.escape(label)
    msg_esc = html.escape(message)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{height}" role="img" aria-label="{title}">'
        f"<title>{title}</title>"
        f'<linearGradient id="s" x2="0" y2="100%">'
        f'<stop offset="0" stop-color="#bbb" stop-opacity=".1"/>'
        f'<stop offset="1" stop-opacity=".1"/>'
        f"</linearGradient>"
        f'<clipPath id="r"><rect width="{total_w}" height="{height}" rx="3" fill="#fff"/></clipPath>'
        f'<g clip-path="url(#r)">'
        f'<rect width="{left_w}" height="{height}" fill="{label_color}"/>'
        f'<rect x="{left_w}" width="{right_w}" height="{height}" fill="{message_color}"/>'
        f'<rect width="{total_w}" height="{height}" fill="url(#s)"/>'
        f"</g>"
        f"{icon_el}"
        f'<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" '
        f'text-rendering="geometricPrecision" font-size="11">'
        f'<text aria-hidden="true" x="{lbl_cx:.1f}" y="15" fill="#010101" fill-opacity=".3">{lbl_esc}</text>'
        f'<text x="{lbl_cx:.1f}" y="14" fill="#ffffff">{lbl_esc}</text>'
        f'<text aria-hidden="true" x="{msg_cx:.1f}" y="15" fill="#010101" fill-opacity=".3">{msg_esc}</text>'
        f'<text x="{msg_cx:.1f}" y="14" fill="#ffffff">{msg_esc}</text>'
        f"</g></svg>"
    )


def badge_spec_for_report(report: RepoReport) -> dict[str, Any]:
    """Return badge label, message, hex color, and Shields.io endpoint payload for a scored repo."""
    score = report.scores.score
    grade = report.scores.grade
    if score >= 100:
        label = "no claude"
        message = "certified 100/100"
        color = "#059669"
        shields_color = "059669"
    elif grade == "B":
        label = "claude-free"
        message = f"{score}/100 · B"
        color = "#0d9488"
        shields_color = "0d9488"
    elif grade == "C":
        label = "boycott-claude"
        message = f"{score}/100 · C"
        color = "#525252"
        shields_color = "525252"
    elif grade == "D":
        label = "boycott-claude"
        message = f"{score}/100 · D"
        color = "#d97706"
        shields_color = "d97706"
    else:
        label = "boycott-claude"
        message = f"{score}/100 · F"
        color = "#dc2626"
        shields_color = "dc2626"

    return {
        "label": label,
        "message": message,
        "color": color,
        "shields_endpoint": {
            "schemaVersion": 1,
            "label": label,
            "message": message,
            "color": shields_color,
            "labelColor": "171717",
        },
    }


def render_repo_badge_svg(report: RepoReport) -> str:
    spec = badge_spec_for_report(report)
    return render_flat_badge_svg(
        spec["label"],
        spec["message"],
        label_color="#171717",
        message_color=spec["color"],
        icon="slash-box",
    )


def static_pledge_badges() -> dict[str, str]:
    """Return filename -> content map for universal opt-in GitHub README badges."""
    return {
        "no-claude.svg": render_flat_badge_svg(
            "no claude",
            "built without claude",
            label_color="#171717",
            message_color="#059669",
            icon="slash-box",
        ),
        "no-claude-lg.svg": render_flat_badge_svg(
            "no claude",
            "built without claude",
            label_color="#171717",
            message_color="#059669",
            icon="slash-box",
            large=True,
        ),
        "no-claude-mono.svg": render_flat_badge_svg(
            "no claude",
            "0% anthropic",
            label_color="#171717",
            message_color="#333333",
            icon="slash-box",
        ),
        "open-weights-endorsed.svg": render_flat_badge_svg(
            "open weights",
            "endorsed",
            label_color="#171717",
            message_color="#059669",
            icon="open-weights",
        ),
        "open-weights-endorsed-lg.svg": render_flat_badge_svg(
            "open weights",
            "endorsed",
            label_color="#171717",
            message_color="#059669",
            icon="open-weights",
            large=True,
        ),
        "no-claude.json": json.dumps(
            {
                "schemaVersion": 1,
                "label": "no claude",
                "message": "built without claude",
                "color": "059669",
                "labelColor": "171717",
            },
            separators=(",", ":"),
        ),
        "open-weights-endorsed.json": json.dumps(
            {
                "schemaVersion": 1,
                "label": "open weights",
                "message": "endorsed",
                "color": "059669",
                "labelColor": "171717",
            },
            separators=(",", ":"),
        ),
    }


def export_badges(reports: list[RepoReport], badges_dir: Path) -> int:
    """Write all static pledge badges and per-repo SVG + Shields.io JSON badges."""
    badges_dir.mkdir(parents=True, exist_ok=True)
    written = 0

    for filename, content in static_pledge_badges().items():
        (badges_dir / filename).write_text(content, encoding="utf-8")
        written += 1

    for rep in reports:
        owner, name = rep.repo.split("/", 1)
        owner_dir = badges_dir / owner.lower()
        owner_dir.mkdir(parents=True, exist_ok=True)
        base = name.lower()
        spec = badge_spec_for_report(rep)
        (owner_dir / f"{base}.svg").write_text(
            render_flat_badge_svg(
                spec["label"],
                spec["message"],
                label_color="#171717",
                message_color=spec["color"],
                icon="slash-box",
            ),
            encoding="utf-8",
        )
        (owner_dir / f"{base}.json").write_text(
            json.dumps(spec["shields_endpoint"], separators=(",", ":")),
            encoding="utf-8",
        )
        written += 2

    return written
