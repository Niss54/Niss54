#!/usr/bin/env python3
"""Generate dark & light SVG analytics dashboards for Niss54's GitHub profile README.

Zero third-party dependencies (Python 3.10+ stdlib only).
Never writes repository names into public SVGs — only aggregated counts.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GRAPHQL_URL = "https://api.github.com/graphql"
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

THEMES: dict[str, dict[str, Any]] = {
    "dark": {
        "bg_start": "#0B1120",
        "bg_end": "#050816",
        "panel_bg": "#0D1526",
        "panel_border": "#1E293B",
        "card_bg": "#0F1930",
        "card_border": "#22304D",
        "text_primary": "#F1F5F9",
        "text_secondary": "#94A3B8",
        "text_muted": "#64748B",
        "grid": "#1E293B",
        "accent_cyan": "#00E5FF",
        "accent_sky": "#38BDF8",
        "accent_violet": "#A78BFA",
        "accent_purple": "#7C3AED",
        "accent_emerald": "#10B981",
        "accent_rose": "#F43F5E",
        "border_a": "#7C3AED",
        "border_b": "#22D3EE",
        "border_c": "#10B981",
        "pill_bg": "#0A1F33",
        "pill_border": "#0EA5E9",
        "pill_text": "#38BDF8",
        "pill_alt_bg": "#0D2A24",
        "pill_alt_border": "#10B981",
        "pill_alt_text": "#34D399",
        "heat": ["#131C31", "#3B1E6E", "#7C3AED", "#0EA5E9", "#00E5FF"],
        "heat_stroke": "#1E293B",
        "bar_zero": "#1E293B",
        "track": "#1E293B",
        "area_top_opacity": "0.38",
        "area_mid_opacity": "0.14",
        "scan_opacity": "0.035",
        "glow": True,
    },
    "light": {
        "bg_start": "#FFFFFF",
        "bg_end": "#F4F7FC",
        "panel_bg": "#F8FAFC",
        "panel_border": "#E2E8F0",
        "card_bg": "#FFFFFF",
        "card_border": "#CBD5E1",
        "text_primary": "#0F172A",
        "text_secondary": "#475569",
        "text_muted": "#64748B",
        "grid": "#E2E8F0",
        "accent_cyan": "#0284C7",
        "accent_sky": "#0EA5E9",
        "accent_violet": "#7C3AED",
        "accent_purple": "#6D28D9",
        "accent_emerald": "#059669",
        "accent_rose": "#E11D48",
        "border_a": "#6366F1",
        "border_b": "#0284C7",
        "border_c": "#059669",
        "pill_bg": "#E0F2FE",
        "pill_border": "#7DD3FC",
        "pill_text": "#0369A1",
        "pill_alt_bg": "#D1FAE5",
        "pill_alt_border": "#6EE7B7",
        "pill_alt_text": "#047857",
        "heat": ["#E2E8F0", "#DDD6FE", "#8B5CF6", "#0EA5E9", "#0369A1"],
        "heat_stroke": "#CBD5E1",
        "bar_zero": "#CBD5E1",
        "track": "#E2E8F0",
        "area_top_opacity": "0.28",
        "area_mid_opacity": "0.08",
        "scan_opacity": "0.0",
        "glow": False,
    },
}

FONT_SANS = "'Segoe UI', 'Liberation Sans', 'Noto Sans', Arial, sans-serif"
FONT_MONO = "'JetBrains Mono', 'DejaVu Sans Mono', 'Consolas', monospace"


def graphql_request(query: str, variables: dict[str, Any], token: str) -> dict[str, Any]:
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "Niss54-Profile-Stats-Generator",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {body[:400]}") from exc
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors']}")
    return data["data"]


def fetch_github_stats(login: str, year: int, token: str) -> dict[str, Any]:
    date_from = f"{year}-01-01T00:00:00Z"
    date_to = f"{year}-12-31T23:59:59Z"

    main_query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        name
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          totalPullRequestReviewContributions
          totalRepositoryContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                weekday
              }
            }
          }
        }
      }
    }
    """
    main_data = graphql_request(
        main_query,
        {"login": login, "from": date_from, "to": date_to},
        token,
    )["user"]

    def fetch_items(field_name: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        cursor: str | None = None
        year_prefix = f"{year}-"
        q = f"""
        query($login: String!, $after: String) {{
          user(login: $login) {{
            {field_name}(first: 100, after: $after, orderBy: {{field: CREATED_AT, direction: DESC}}) {{
              pageInfo {{ hasNextPage endCursor }}
              nodes {{ state createdAt }}
            }}
          }}
        }}
        """
        while True:
            conn = graphql_request(q, {"login": login, "after": cursor}, token)["user"][field_name]
            nodes = conn["nodes"]
            if not nodes:
                break
            reached_older = False
            for node in nodes:
                created = node["createdAt"]
                if created.startswith(year_prefix):
                    items.append(node)
                elif created < f"{year}-01-01":
                    reached_older = True
            if reached_older or not conn["pageInfo"]["hasNextPage"]:
                break
            cursor = conn["pageInfo"]["endCursor"]
        return items

    prs = fetch_items("pullRequests")
    issues = fetch_items("issues")

    return normalize_stats(login, year, main_data["contributionsCollection"], prs, issues)


def normalize_stats(
    login: str,
    year: int,
    cc: dict[str, Any],
    prs: list[dict[str, Any]],
    issues: list[dict[str, Any]],
) -> dict[str, Any]:
    weeks_raw = cc["contributionCalendar"]["weeks"]
    year_prefix = f"{year}-"

    monthly_contrib = [0] * 12
    weekly_contrib: list[dict[str, Any]] = []
    all_days: list[dict[str, Any]] = []

    for w in weeks_raw:
        days = w["contributionDays"]
        w_sum = 0
        for d in days:
            cnt = int(d["contributionCount"])
            dt = d["date"]
            w_sum += cnt
            all_days.append({"date": dt, "count": cnt, "weekday": d.get("weekday")})
            if dt.startswith(year_prefix):
                m_idx = int(dt[5:7]) - 1
                monthly_contrib[m_idx] += cnt
        if days:
            weekly_contrib.append({"start": days[0]["date"], "count": w_sum})

    total_contrib = int(cc["contributionCalendar"]["totalContributions"])
    active_days = sum(1 for d in all_days if d["count"] > 0)
    avg_active = (total_contrib / active_days) if active_days else 0.0
    peak_day = max(all_days, key=lambda d: d["count"]) if all_days else {"date": f"{year}-01-01", "count": 0}
    peak_month_idx = max(range(12), key=lambda i: monthly_contrib[i])

    # PR breakdown for the target year
    pr_monthly = [0] * 12
    pr_merged = pr_open = pr_closed = 0
    for p in prs:
        if not p["createdAt"].startswith(year_prefix):
            continue
        m_idx = int(p["createdAt"][5:7]) - 1
        pr_monthly[m_idx] += 1
        state = p["state"].upper()
        if state == "MERGED":
            pr_merged += 1
        elif state == "OPEN":
            pr_open += 1
        else:
            pr_closed += 1

    # Issue breakdown for the target year
    issue_monthly = [0] * 12
    issue_open = issue_closed = 0
    for iss in issues:
        if not iss["createdAt"].startswith(year_prefix):
            continue
        m_idx = int(iss["createdAt"][5:7]) - 1
        issue_monthly[m_idx] += 1
        state = iss["state"].upper()
        if state == "OPEN":
            issue_open += 1
        else:
            issue_closed += 1

    pr_total = pr_merged + pr_open + pr_closed
    issue_total = issue_open + issue_closed

    return {
        "login": login,
        "year": year,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "restricted_count": int(cc.get("restrictedContributionsCount", 0)),
        "total_contributions": total_contrib,
        "active_days": active_days,
        "avg_active": round(avg_active, 1),
        "commits": int(cc.get("totalCommitContributions", 0)),
        "reviews": int(cc.get("totalPullRequestReviewContributions", 0)),
        "repos_created": int(cc.get("totalRepositoryContributions", 0)),
        "peak_day": peak_day,
        "peak_month_idx": peak_month_idx,
        "monthly_contributions": monthly_contrib,
        "weekly_contributions": weekly_contrib,
        "weeks": weeks_raw,
        "pr_total": pr_total,
        "pr_merged": pr_merged,
        "pr_open": pr_open,
        "pr_closed": pr_closed,
        "pr_monthly": pr_monthly,
        "issue_total": issue_total,
        "issue_open": issue_open,
        "issue_closed": issue_closed,
        "issue_monthly": issue_monthly,
    }


def nice_ceil(value: int, fallback: int = 10) -> int:
    if value <= 0:
        return fallback
    if value <= 4:
        return 4
    if value <= 10:
        return int(math.ceil(value / 2.0) * 2)
    if value <= 30:
        return int(math.ceil(value / 6.0) * 6)
    mag = 10 ** max(0, int(math.log10(value)) - 1)
    step = mag if value / mag <= 12 else mag * 2
    if value / step < 3:
        step = max(10, step // 2)
    # Ensure step produces an even midpoint for 0 / mid / max ticks
    total = int(math.ceil(value / step) * step)
    if total % 2 != 0:
        total += 1
    return total


def format_short_date(iso_date: str) -> str:
    try:
        dt = datetime.strptime(iso_date[:10], "%Y-%m-%d")
        return f"{MONTH_NAMES[dt.month - 1]} {dt.day}"
    except ValueError:
        return iso_date


def fmt_num(n: int) -> str:
    return f"{n:,}"


def smooth_svg_path(points: list[tuple[float, float]], min_y: float, max_y: float) -> str:
    """Clamped Catmull-Rom cubic Bezier SVG path staying strictly inside [min_y, max_y]."""
    if not points:
        return ""
    if len(points) == 1:
        return f"M {points[0][0]:.1f},{points[0][1]:.1f}"
    parts = [f"M {points[0][0]:.1f},{points[0][1]:.1f}"]
    n = len(points)
    for i in range(n - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[i + 2] if i + 2 < n else points[i + 1]
        cp1x = p1[0] + (p2[0] - p0[0]) / 6.0
        cp1y = max(min_y, min(max_y, p1[1] + (p2[1] - p0[1]) / 6.0))
        cp2x = p2[0] - (p3[0] - p1[0]) / 6.0
        cp2y = max(min_y, min(max_y, p2[1] - (p3[1] - p1[1]) / 6.0))
        parts.append(
            f"C {cp1x:.1f},{cp1y:.1f} {cp2x:.1f},{cp2y:.1f} {p2[0]:.1f},{p2[1]:.1f}"
        )
    return " ".join(parts)


def compute_heat_levels(weeks: list[dict[str, Any]]) -> list[int]:
    nonzero = sorted(
        int(d["contributionCount"])
        for w in weeks
        for d in w["contributionDays"]
        if int(d["contributionCount"]) > 0
    )
    if not nonzero:
        return [1, 5, 10, 20]

    def pct(p: float) -> int:
        idx = min(len(nonzero) - 1, max(0, int(round(p * (len(nonzero) - 1)))))
        return nonzero[idx]

    t1 = max(1, pct(0.25))
    t2 = max(t1 + 1, pct(0.55))
    t3 = max(t2 + 1, pct(0.82))
    return [t1, t2, t3]


def heat_color(count: int, thresholds: list[int], palette: list[str]) -> str:
    if count <= 0:
        return palette[0]
    if count <= thresholds[0]:
        return palette[1]
    if count <= thresholds[1]:
        return palette[2]
    if count <= thresholds[2]:
        return palette[3]
    return palette[4]


def svg_defs(prefix: str, t: dict[str, Any]) -> str:
    glow_filter = ""
    if t["glow"]:
        glow_filter = f"""
    <filter id="{prefix}-glow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="2.8" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <filter id="{prefix}-softglow" x="-50%" y="-50%" width="200%" height="200%">
      <feGaussianBlur stdDeviation="4" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>"""
    return f"""  <defs>
    <radialGradient id="{prefix}-bg" cx="25%" cy="10%" r="90%">
      <stop offset="0%" stop-color="{t['bg_start']}"/>
      <stop offset="100%" stop-color="{t['bg_end']}"/>
    </radialGradient>
    <linearGradient id="{prefix}-border" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['border_a']}">
        <animate attributeName="stop-color" values="{t['border_a']};{t['border_b']};{t['border_c']};{t['border_a']}" dur="10s" repeatCount="indefinite"/>
      </stop>
      <stop offset="50%" stop-color="{t['border_b']}">
        <animate attributeName="stop-color" values="{t['border_b']};{t['border_c']};{t['border_a']};{t['border_b']}" dur="10s" repeatCount="indefinite"/>
      </stop>
      <stop offset="100%" stop-color="{t['border_c']}">
        <animate attributeName="stop-color" values="{t['border_c']};{t['border_a']};{t['border_b']};{t['border_c']}" dur="10s" repeatCount="indefinite"/>
      </stop>
    </linearGradient>
    <linearGradient id="{prefix}-line" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['accent_purple']}"/>
      <stop offset="48%" stop-color="{t['accent_cyan']}"/>
      <stop offset="100%" stop-color="{t['accent_emerald']}"/>
    </linearGradient>
    <linearGradient id="{prefix}-area" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{t['accent_cyan']}" stop-opacity="{t['area_top_opacity']}"/>
      <stop offset="58%" stop-color="{t['accent_purple']}" stop-opacity="{t['area_mid_opacity']}"/>
      <stop offset="100%" stop-color="{t['accent_purple']}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="{prefix}-bar" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{t['accent_cyan']}"/>
      <stop offset="100%" stop-color="{t['accent_purple']}" stop-opacity="0.82"/>
    </linearGradient>
    <linearGradient id="{prefix}-bar-peak" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{t['accent_cyan']}"/>
      <stop offset="100%" stop-color="{t['accent_emerald']}"/>
    </linearGradient>
    <linearGradient id="{prefix}-bar-pr" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{t['accent_cyan']}"/>
      <stop offset="100%" stop-color="{t['accent_sky']}" stop-opacity="0.88"/>
    </linearGradient>
    <linearGradient id="{prefix}-bar-issue" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{t['accent_violet']}"/>
      <stop offset="100%" stop-color="{t['accent_purple']}" stop-opacity="0.88"/>
    </linearGradient>
    <pattern id="{prefix}-scan" width="4" height="4" patternUnits="userSpaceOnUse">
      <rect width="4" height="1" fill="{t['accent_sky']}" opacity="{t['scan_opacity']}"/>
    </pattern>{glow_filter}
  </defs>"""


def render_contrib_svg(stats: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    p = f"cg-{theme_name}"
    w, h = 920, 508
    year = stats["year"]
    login = html.escape(stats["login"])
    glow_attr = f' filter="url(#{p}-glow)"' if t["glow"] else ""
    softglow_attr = f' filter="url(#{p}-softglow)"' if t["glow"] else ""

    peak_day = stats["peak_day"]
    peak_day_label = format_short_date(peak_day["date"])
    peak_month_idx = stats["peak_month_idx"]
    monthly = stats["monthly_contributions"]
    weekly = stats["weekly_contributions"]
    weeks_raw = stats["weeks"]

    # Panel A: Weekly trend area graph
    px0, px1 = 68.0, 872.0
    py_top, py_bot = 104.0, 188.0
    pw = px1 - px0
    ph = py_bot - py_top
    max_week = max((wk["count"] for wk in weekly), default=0)
    y_max = nice_ceil(max_week, fallback=20)
    n_weeks = len(weekly)

    pts: list[tuple[float, float]] = []
    for i, wk in enumerate(weekly):
        x = px0 + (i / max(1, n_weeks - 1)) * pw
        y = py_bot - (wk["count"] / y_max) * ph
        pts.append((x, y))

    line_d = smooth_svg_path(pts, py_top, py_bot)
    area_d = f"{line_d} L {pts[-1][0]:.1f},{py_bot:.1f} L {pts[0][0]:.1f},{py_bot:.1f} Z" if pts else ""

    # Grid lines for Panel A
    grid_parts = []
    for frac in (0.0, 0.5, 1.0):
        gy = py_bot - frac * ph
        gv = int(round(frac * y_max))
        dash = ' stroke-dasharray="3,4"' if frac > 0 else ""
        grid_parts.append(
            f'<line x1="{px0:.1f}" y1="{gy:.1f}" x2="{px1:.1f}" y2="{gy:.1f}" stroke="{t["grid"]}" stroke-width="1"{dash}/>'
            f'<text x="{px0 - 10:.1f}" y="{gy + 3.5:.1f}" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" fill="{t["text_muted"]}">{gv}</text>'
        )

    # Month axis ticks for Panel A (centered nicely across the 12 months)
    month_ticks_a = []
    for m_idx, m_name in enumerate(MONTH_NAMES):
        mx = px0 + ((m_idx + 0.5) / 12.0) * pw
        month_ticks_a.append(
            f'<text x="{mx:.1f}" y="206" text-anchor="middle" font-family="{FONT_SANS}" font-size="10" fill="{t["text_muted"]}">{m_name}</text>'
        )

    # Peak week marker & callout
    peak_wk_svg = ""
    if weekly:
        pw_idx = max(range(len(weekly)), key=lambda i: weekly[i]["count"])
        pk_x, pk_y = pts[pw_idx]
        pk_wk = weekly[pw_idx]
        pk_text = f"Peak wk: {fmt_num(pk_wk['count'])} ({format_short_date(pk_wk['start'])})"
        tag_w = max(136, len(pk_text) * 6.0 + 18)
        if pk_x > (px0 + px1) * 0.55:
            tag_x = pk_x - tag_w - 14
        else:
            tag_x = pk_x + 14
        tag_x = max(px0 + 4, min(px1 - tag_w - 4, tag_x))
        tag_y = max(py_top - 4, min(py_bot - 28, pk_y - 9))
        peak_wk_svg = f"""
      <line x1="{pk_x:.1f}" y1="{pk_y:.1f}" x2="{pk_x:.1f}" y2="{py_bot:.1f}" stroke="{t['accent_cyan']}" stroke-width="1" stroke-dasharray="2,3" opacity="0.55"/>
      <circle cx="{pk_x:.1f}" cy="{pk_y:.1f}" r="7" fill="{t['accent_cyan']}" opacity="0.22">
        <animate attributeName="r" values="6;11;6" dur="2.6s" repeatCount="indefinite"/>
        <animate attributeName="opacity" values="0.35;0.05;0.35" dur="2.6s" repeatCount="indefinite"/>
      </circle>
      <circle cx="{pk_x:.1f}" cy="{pk_y:.1f}" r="3.8" fill="{t['accent_cyan']}" stroke="{t['bg_start']}" stroke-width="1.5"{glow_attr}/>
      <rect x="{tag_x:.1f}" y="{tag_y:.1f}" width="{tag_w:.1f}" height="18" rx="9" fill="{t['pill_bg']}" stroke="{t['pill_border']}" stroke-width="0.9"/>
      <text x="{tag_x + tag_w / 2:.1f}" y="{tag_y + 12.2:.1f}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9" font-weight="700" fill="{t['pill_text']}">{html.escape(pk_text)}</text>"""

        # Latest week dot
        lx, ly = pts[-1]
        peak_wk_svg += f"""
      <circle cx="{lx:.1f}" cy="{ly:.1f}" r="3.4" fill="{t['accent_emerald']}" stroke="{t['bg_start']}" stroke-width="1.4"/>"""

    # Panel B: Monthly bar chart
    bx0, bx1 = 48.0, 872.0
    bw = bx1 - bx0
    slot_w = bw / 12.0
    bar_w = 34.0
    by_base = 319.0
    by_max_h = 56.0
    max_month = max(monthly, default=0)

    bars_svg = []
    for m_idx, val in enumerate(monthly):
        cx = bx0 + (m_idx + 0.5) * slot_w
        bx = cx - bar_w / 2.0
        is_peak = m_idx == peak_month_idx and val > 0
        if val > 0 and max_month > 0:
            bh = max(4.0, (val / max_month) * by_max_h)
            by = by_base - bh
            grad_id = f"{p}-bar-peak" if is_peak else f"{p}-bar"
            flt = softglow_attr if is_peak else ""
            bars_svg.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="5" fill="url(#{grad_id})"{flt}>'
                f'<title>{MONTH_NAMES[m_idx]} {year}: {fmt_num(val)} contributions</title></rect>'
            )
            lbl_color = t["accent_cyan"] if is_peak else t["text_primary"]
            lbl_weight = "700" if is_peak else "600"
            bars_svg.append(
                f'<text x="{cx:.1f}" y="{by - 6:.1f}" text-anchor="middle" font-family="{FONT_MONO}" font-size="10" font-weight="{lbl_weight}" fill="{lbl_color}">{fmt_num(val)}</text>'
            )
        else:
            bars_svg.append(
                f'<rect x="{bx:.1f}" y="{by_base - 2:.1f}" width="{bar_w:.1f}" height="2" rx="1" fill="{t["bar_zero"]}">'
                f'<title>{MONTH_NAMES[m_idx]} {year}: 0 contributions</title></rect>'
                f'<text x="{cx:.1f}" y="{by_base - 7:.1f}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.5" fill="{t["text_muted"]}">0</text>'
            )
        m_color = t["accent_cyan"] if is_peak else t["text_muted"]
        m_weight = "700" if is_peak else "500"
        bars_svg.append(
            f'<text x="{cx:.1f}" y="335" text-anchor="middle" font-family="{FONT_SANS}" font-size="10" font-weight="{m_weight}" fill="{m_color}">{MONTH_NAMES[m_idx]}</text>'
        )

    # Panel C: Daily contribution heatmap matrix (53 cols x 7 rows)
    thresholds = compute_heat_levels(weeks_raw)
    palette = t["heat"]
    cell_size = 11.4
    cell_gap = 2.6
    pitch = cell_size + cell_gap
    grid_total_w = len(weeks_raw) * pitch - cell_gap
    hx0 = 88.0 + max(0.0, (780.0 - grid_total_w) / 2.0)
    hy0 = 382.0

    heat_cells = []
    for wi, wk in enumerate(weeks_raw):
        cx = hx0 + wi * pitch
        for d in wk["contributionDays"]:
            wd = d.get("weekday")
            if wd is None:
                dt = datetime.strptime(d["date"][:10], "%Y-%m-%d")
                wd = (dt.weekday() + 1) % 7  # Sunday=0..Saturday=6
            cy = hy0 + int(wd) * pitch
            cnt = int(d["contributionCount"])
            fill = heat_color(cnt, thresholds, palette)
            stroke = f' stroke="{t["heat_stroke"]}" stroke-width="0.6"' if cnt == 0 else ""
            lbl = "contribution" if cnt == 1 else "contributions"
            heat_cells.append(
                f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell_size:.1f}" height="{cell_size:.1f}" rx="2.4" fill="{fill}"{stroke}>'
                f'<title>{html.escape(d["date"])}: {cnt} {lbl}</title></rect>'
            )

    day_labels = [
        (1, "Mon"),
        (3, "Wed"),
        (5, "Fri"),
    ]
    day_labels_svg = "".join(
        f'<text x="{hx0 - 10:.1f}" y="{hy0 + row * pitch + 9.2:.1f}" text-anchor="end" font-family="{FONT_SANS}" font-size="9.5" fill="{t["text_muted"]}">{name}</text>'
        for row, name in day_labels
    )

    # Legend squares
    leg_x = 768.0
    leg_parts = [f'<text x="{leg_x - 8:.1f}" y="374" text-anchor="end" font-family="{FONT_SANS}" font-size="9.5" fill="{t["text_muted"]}">Less</text>']
    for i, col in enumerate(palette):
        sx = leg_x + i * 14.0
        st = f' stroke="{t["heat_stroke"]}" stroke-width="0.6"' if i == 0 else ""
        leg_parts.append(f'<rect x="{sx:.1f}" y="365" width="10.5" height="10.5" rx="2.2" fill="{col}"{st}/>')
    leg_parts.append(f'<text x="{leg_x + 5 * 14.0 + 4:.1f}" y="374" font-family="{FONT_SANS}" font-size="9.5" fill="{t["text_muted"]}">More</text>')

    peak_badge_text = f"PEAK DAY: {peak_day['count']} ({peak_day_label})"
    peak_badge_w = max(142, len(peak_badge_text) * 6.5 + 24)
    peak_badge_x = w - 24 - peak_badge_w

    subtitle = (
        f"{fmt_num(stats['total_contributions'])} contributions  •  "
        f"{stats['active_days']} active days  •  "
        f"Avg {stats['avg_active']:.1f} / active day"
    )
    peak_month_txt = f"Peak: {MONTH_NAMES[peak_month_idx]} ({fmt_num(monthly[peak_month_idx])})"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Contribution Activity {year} for {login}">
{svg_defs(p, t)}

  <!-- Outer Card -->
  <rect x="2" y="2" width="{w - 4}" height="{h - 4}" rx="16" fill="url(#{p}-bg)" stroke="url(#{p}-border)" stroke-width="1.6"/>
  <rect x="2" y="2" width="{w - 4}" height="{h - 4}" rx="16" fill="url(#{p}-scan)" pointer-events="none"/>

  <!-- Header -->
  <circle cx="34" cy="34" r="5" fill="{t['accent_cyan']}"{glow_attr}>
    <animate attributeName="opacity" values="1;0.45;1" dur="2.2s" repeatCount="indefinite"/>
  </circle>
  <text x="48" y="39" font-family="{FONT_SANS}" font-size="15.5" font-weight="800" letter-spacing="1.2" fill="{t['text_primary']}">CONTRIBUTION ACTIVITY · {year}</text>
  <text x="48" y="57" font-family="{FONT_MONO}" font-size="10.5" fill="{t['text_secondary']}">{html.escape(subtitle)}</text>

  <!-- Peak Day Badge -->
  <rect x="{peak_badge_x:.1f}" y="24" width="{peak_badge_w:.1f}" height="28" rx="14" fill="{t['pill_bg']}" stroke="{t['pill_border']}" stroke-width="1"/>
  <text x="{peak_badge_x + peak_badge_w / 2:.1f}" y="42" text-anchor="middle" font-family="{FONT_MONO}" font-size="10" font-weight="700" fill="{t['pill_text']}">{html.escape(peak_badge_text)}</text>

  <!-- Panel A: Weekly Trend Area Graph -->
  <rect x="24" y="72" width="872" height="146" rx="12" fill="{t['panel_bg']}" stroke="{t['panel_border']}" stroke-width="1"/>
  <text x="42" y="90" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="1.1" fill="{t['text_secondary']}">WEEKLY CONTRIBUTION TREND</text>
  <text x="878" y="90" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" fill="{t['text_muted']}">{n_weeks} weeks · Jan – Dec</text>
  {''.join(grid_parts)}
  <path d="{area_d}" fill="url(#{p}-area)"/>
  <path d="{line_d}" fill="none" stroke="url(#{p}-line)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"{glow_attr}/>
  {peak_wk_svg}
  {''.join(month_ticks_a)}

  <!-- Panel B: Monthly Bar Breakdown -->
  <rect x="24" y="228" width="872" height="118" rx="12" fill="{t['panel_bg']}" stroke="{t['panel_border']}" stroke-width="1"/>
  <text x="42" y="246" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="1.1" fill="{t['text_secondary']}">MONTHLY BREAKDOWN</text>
  <text x="878" y="246" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" font-weight="700" fill="{t['accent_cyan']}">{html.escape(peak_month_txt)}</text>
  <line x1="42" y1="{by_base:.1f}" x2="878" y2="{by_base:.1f}" stroke="{t['grid']}" stroke-width="1"/>
  {''.join(bars_svg)}

  <!-- Panel C: Daily Heatmap -->
  <rect x="24" y="356" width="872" height="122" rx="12" fill="{t['panel_bg']}" stroke="{t['panel_border']}" stroke-width="1"/>
  <text x="42" y="374" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="1.1" fill="{t['text_secondary']}">DAILY CONTRIBUTION HEATMAP</text>
  {''.join(leg_parts)}
  {day_labels_svg}
  {''.join(heat_cells)}

  <!-- Footer -->
  <text x="34" y="496" font-family="{FONT_MONO}" font-size="9" fill="{t['text_muted']}">github.com/{login}</text>
  <text x="886" y="496" text-anchor="end" font-family="{FONT_MONO}" font-size="9" fill="{t['text_muted']}">Updated {html.escape(stats['updated_at'])}</text>
</svg>
"""


def render_pr_issues_svg(stats: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    p = f"pr-{theme_name}"
    w, h = 920, 420
    year = stats["year"]
    login = html.escape(stats["login"])
    glow_attr = f' filter="url(#{p}-glow)"' if t["glow"] else ""

    pr_total = stats["pr_total"]
    pr_merged = stats["pr_merged"]
    pr_open = stats["pr_open"]
    pr_closed = stats["pr_closed"]
    issue_total = stats["issue_total"]
    issue_open = stats["issue_open"]
    issue_closed = stats["issue_closed"]
    pr_monthly = stats["pr_monthly"]
    issue_monthly = stats["issue_monthly"]

    merge_rate = (pr_merged / pr_total * 100.0) if pr_total else 0.0
    open_pr_pct = (pr_open / pr_total * 100.0) if pr_total else 0.0
    closed_pr_pct = (pr_closed / pr_total * 100.0) if pr_total else 0.0
    issue_open_pct = (issue_open / issue_total * 100.0) if issue_total else 0.0
    issue_closed_pct = (issue_closed / issue_total * 100.0) if issue_total else 0.0

    # Top KPI cards (4 cards spanning x=24..896)
    kpis = [
        (
            "PULL REQUESTS RAISED",
            fmt_num(pr_total),
            f"{pr_merged} merged • {pr_open} open • {pr_closed} closed",
            t["accent_cyan"],
        ),
        (
            "ISSUES RAISED",
            fmt_num(issue_total),
            f"{issue_open} open • {issue_closed} closed",
            t["accent_violet"],
        ),
        (
            "PR MERGE RATE",
            f"{merge_rate:.1f}%",
            f"{pr_merged} of {pr_total} PRs merged",
            t["accent_emerald"],
        ),
        (
            "CODE REVIEWS",
            fmt_num(stats["reviews"]),
            f"{fmt_num(stats['commits'])} commits • {stats['repos_created']} repos",
            t["accent_sky"],
        ),
    ]
    kpi_svg = []
    kw, kh, kgap = 209.0, 74.0, 12.0
    for i, (label, val, sub, color) in enumerate(kpis):
        kx = 24.0 + i * (kw + kgap)
        kpi_svg.append(f"""
  <rect x="{kx:.1f}" y="72" width="{kw:.1f}" height="{kh:.1f}" rx="12" fill="{t['card_bg']}" stroke="{t['card_border']}" stroke-width="1"/>
  <rect x="{kx + 12:.1f}" y="72" width="{kw - 24:.1f}" height="3" rx="1.5" fill="{color}"/>
  <text x="{kx + 16:.1f}" y="94" font-family="{FONT_SANS}" font-size="9.2" font-weight="700" letter-spacing="0.9" fill="{t['text_muted']}">{html.escape(label)}</text>
  <text x="{kx + 16:.1f}" y="121" font-family="{FONT_MONO}" font-size="24" font-weight="800" fill="{color}">{html.escape(val)}</text>
  <text x="{kx + 16:.1f}" y="137" font-family="{FONT_MONO}" font-size="9" fill="{t['text_secondary']}">{html.escape(sub)}</text>""")

    # Left Panel: Grouped Monthly PRs & Issues Bar Chart
    gx0, gx1 = 58.0, 554.0
    gy_top, gy_bot = 216.0, 344.0
    gw = gx1 - gx0
    gh = gy_bot - gy_top
    max_val = max(max(pr_monthly, default=0), max(issue_monthly, default=0))
    y_max = nice_ceil(max_val, fallback=10)

    pr_grid = []
    for frac in (0.0, 0.5, 1.0):
        gy = gy_bot - frac * gh
        gv = int(round(frac * y_max))
        dash = ' stroke-dasharray="3,4"' if frac > 0 else ""
        pr_grid.append(
            f'<line x1="{gx0:.1f}" y1="{gy:.1f}" x2="{gx1:.1f}" y2="{gy:.1f}" stroke="{t["grid"]}" stroke-width="1"{dash}/>'
            f'<text x="{gx0 - 8:.1f}" y="{gy + 3.5:.1f}" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" fill="{t["text_muted"]}">{gv}</text>'
        )

    slot_w = gw / 12.0
    sub_bw = 13.0
    pair_gap = 3.0
    grouped_bars = []
    for m_idx in range(12):
        cx = gx0 + (m_idx + 0.5) * slot_w
        pr_v = pr_monthly[m_idx]
        is_v = issue_monthly[m_idx]
        pr_x = cx - pair_gap / 2.0 - sub_bw
        is_x = cx + pair_gap / 2.0

        # PR bar
        if pr_v > 0:
            bh = max(4.0, (pr_v / y_max) * gh)
            by = gy_bot - bh
            grouped_bars.append(
                f'<rect x="{pr_x:.1f}" y="{by:.1f}" width="{sub_bw:.1f}" height="{bh:.1f}" rx="3" fill="url(#{p}-bar-pr)">'
                f'<title>{MONTH_NAMES[m_idx]} {year}: {pr_v} PRs raised</title></rect>'
                f'<text x="{pr_x + sub_bw / 2:.1f}" y="{by - 5:.1f}" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.8" font-weight="700" fill="{t["accent_cyan"]}">{pr_v}</text>'
            )
        else:
            grouped_bars.append(
                f'<rect x="{pr_x:.1f}" y="{gy_bot - 2:.1f}" width="{sub_bw:.1f}" height="2" rx="1" fill="{t["bar_zero"]}"/>'
            )

        # Issue bar
        if is_v > 0:
            bh = max(4.0, (is_v / y_max) * gh)
            by = gy_bot - bh
            grouped_bars.append(
                f'<rect x="{is_x:.1f}" y="{by:.1f}" width="{sub_bw:.1f}" height="{bh:.1f}" rx="3" fill="url(#{p}-bar-issue)">'
                f'<title>{MONTH_NAMES[m_idx]} {year}: {is_v} issues raised</title></rect>'
                f'<text x="{is_x + sub_bw / 2:.1f}" y="{by - 5:.1f}" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.8" font-weight="700" fill="{t["accent_violet"]}">{is_v}</text>'
            )
        else:
            grouped_bars.append(
                f'<rect x="{is_x:.1f}" y="{gy_bot - 2:.1f}" width="{sub_bw:.1f}" height="2" rx="1" fill="{t["bar_zero"]}"/>'
            )

        grouped_bars.append(
            f'<text x="{cx:.1f}" y="362" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.8" fill="{t["text_muted"]}">{MONTH_NAMES[m_idx]}</text>'
        )

    # Right Panel: PR Donut Ring + Issues Stacked Bar
    dcx, dcy, dr = 656.0, 248.0, 39.0
    circ = 2.0 * math.pi * dr
    donut_segs = []
    if pr_total > 0:
        segments = [
            (pr_merged, t["accent_emerald"], "Merged"),
            (pr_open, t["accent_cyan"], "Open"),
            (pr_closed, t["accent_rose"], "Closed"),
        ]
        offset = 0.0
        for count, color, lbl in segments:
            if count <= 0:
                continue
            seg_len = (count / pr_total) * circ
            # Tiny visual gap between arcs only when multiple slices exist
            gap = 2.0 if sum(1 for c, _, _ in segments if c > 0) > 1 and seg_len > 4 else 0.0
            draw_len = max(1.0, seg_len - gap)
            donut_segs.append(
                f'<circle cx="{dcx:.1f}" cy="{dcy:.1f}" r="{dr:.1f}" fill="none" stroke="{color}" stroke-width="12.5" '
                f'stroke-dasharray="{draw_len:.2f} {circ:.2f}" stroke-dashoffset="{-offset:.2f}" '
                f'transform="rotate(-90 {dcx:.1f} {dcy:.1f})" stroke-linecap="butt">'
                f'<title>PR {lbl}: {count}</title></circle>'
            )
            offset += seg_len

    # Issues progress bar
    ibar_x, ibar_y, ibar_w, ibar_h = 608.0, 336.0, 268.0, 12.0
    open_w = (issue_open / issue_total * ibar_w) if issue_total else 0.0
    closed_w = ibar_w - open_w if issue_total and issue_closed > 0 else 0.0

    issue_bar_rects = [f'<rect x="{ibar_x:.1f}" y="{ibar_y:.1f}" width="{ibar_w:.1f}" height="{ibar_h:.1f}" rx="6" fill="{t["track"]}"/>']
    if issue_total > 0:
        if open_w > 0:
            rx_open = 6 if closed_w == 0 else 6
            issue_bar_rects.append(
                f'<rect x="{ibar_x:.1f}" y="{ibar_y:.1f}" width="{open_w:.1f}" height="{ibar_h:.1f}" rx="{rx_open}" fill="{t["accent_violet"]}"/>'
            )
        if closed_w > 0:
            if open_w > 0:
                # Overlap seam cleanly with a straight left edge
                issue_bar_rects.append(
                    f'<rect x="{ibar_x + open_w:.1f}" y="{ibar_y:.1f}" width="{closed_w:.1f}" height="{ibar_h:.1f}" rx="6" fill="{t["accent_emerald"]}"/>'
                    f'<rect x="{ibar_x + open_w:.1f}" y="{ibar_y:.1f}" width="{min(6.0, closed_w):.1f}" height="{ibar_h:.1f}" fill="{t["accent_emerald"]}"/>'
                    f'<rect x="{ibar_x + max(0.0, open_w - 6.0):.1f}" y="{ibar_y:.1f}" width="{min(6.0, open_w):.1f}" height="{ibar_h:.1f}" fill="{t["accent_violet"]}"/>'
                )
            else:
                issue_bar_rects.append(
                    f'<rect x="{ibar_x:.1f}" y="{ibar_y:.1f}" width="{closed_w:.1f}" height="{ibar_h:.1f}" rx="6" fill="{t["accent_emerald"]}"/>'
                )

    pill_text = f"{merge_rate:.1f}% MERGE RATE"
    pill_w = 136.0
    pill_x = w - 24 - pill_w

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Pull Requests and Issues {year} for {login}">
{svg_defs(p, t)}

  <!-- Outer Card -->
  <rect x="2" y="2" width="{w - 4}" height="{h - 4}" rx="16" fill="url(#{p}-bg)" stroke="url(#{p}-border)" stroke-width="1.6"/>
  <rect x="2" y="2" width="{w - 4}" height="{h - 4}" rx="16" fill="url(#{p}-scan)" pointer-events="none"/>

  <!-- Header -->
  <circle cx="34" cy="34" r="5" fill="{t['accent_violet']}"{glow_attr}>
    <animate attributeName="opacity" values="1;0.45;1" dur="2.4s" repeatCount="indefinite"/>
  </circle>
  <text x="48" y="39" font-family="{FONT_SANS}" font-size="15.5" font-weight="800" letter-spacing="1.2" fill="{t['text_primary']}">PULL REQUESTS &amp; ISSUES · {year}</text>
  <text x="48" y="57" font-family="{FONT_MONO}" font-size="10.5" fill="{t['text_secondary']}">Aggregated across all repositories  •  PRs, Issues, Reviews &amp; Commits</text>

  <!-- Merge Rate Badge -->
  <rect x="{pill_x:.1f}" y="24" width="{pill_w:.1f}" height="28" rx="14" fill="{t['pill_alt_bg']}" stroke="{t['pill_alt_border']}" stroke-width="1"/>
  <text x="{pill_x + pill_w / 2:.1f}" y="42" text-anchor="middle" font-family="{FONT_MONO}" font-size="10" font-weight="700" fill="{t['pill_alt_text']}">{html.escape(pill_text)}</text>

  <!-- Top KPI Cards -->
  {''.join(kpi_svg)}

  <!-- Left Panel: Monthly PRs & Issues Grouped Bar Chart -->
  <rect x="24" y="160" width="548" height="222" rx="12" fill="{t['panel_bg']}" stroke="{t['panel_border']}" stroke-width="1"/>
  <text x="42" y="182" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="1.1" fill="{t['text_secondary']}">MONTHLY PRs &amp; ISSUES RAISED</text>
  <!-- Legend -->
  <rect x="442" y="173" width="9" height="9" rx="2" fill="{t['accent_cyan']}"/>
  <text x="456" y="181.5" font-family="{FONT_SANS}" font-size="9.5" fill="{t['text_secondary']}">PRs ({pr_total})</text>
  <rect x="502" y="173" width="9" height="9" rx="2" fill="{t['accent_violet']}"/>
  <text x="516" y="181.5" font-family="{FONT_SANS}" font-size="9.5" fill="{t['text_secondary']}">Issues ({issue_total})</text>
  {''.join(pr_grid)}
  {''.join(grouped_bars)}

  <!-- Right Panel: PR Donut & Issues Progress -->
  <rect x="588" y="160" width="308" height="222" rx="12" fill="{t['panel_bg']}" stroke="{t['panel_border']}" stroke-width="1"/>
  <text x="608" y="182" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="1.1" fill="{t['text_secondary']}">PR &amp; ISSUE STATUS</text>

  <!-- PR Donut -->
  <circle cx="{dcx:.1f}" cy="{dcy:.1f}" r="{dr:.1f}" fill="none" stroke="{t['track']}" stroke-width="12.5"/>
  {''.join(donut_segs)}
  <text x="{dcx:.1f}" y="{dcy + 4:.1f}" text-anchor="middle" font-family="{FONT_MONO}" font-size="20" font-weight="800" fill="{t['text_primary']}">{pr_total}</text>
  <text x="{dcx:.1f}" y="{dcy + 18:.1f}" text-anchor="middle" font-family="{FONT_SANS}" font-size="8.5" font-weight="600" letter-spacing="0.8" fill="{t['text_muted']}">PRs</text>

  <!-- Donut Legend -->
  <circle cx="722" cy="226" r="4.2" fill="{t['accent_emerald']}"/>
  <text x="733" y="229.5" font-family="{FONT_SANS}" font-size="10.5" font-weight="600" fill="{t['text_primary']}">Merged</text>
  <text x="876" y="229.5" text-anchor="end" font-family="{FONT_MONO}" font-size="10" font-weight="700" fill="{t['accent_emerald']}">{pr_merged} ({merge_rate:.1f}%)</text>

  <circle cx="722" cy="249" r="4.2" fill="{t['accent_cyan']}"/>
  <text x="733" y="252.5" font-family="{FONT_SANS}" font-size="10.5" font-weight="600" fill="{t['text_primary']}">Open</text>
  <text x="876" y="252.5" text-anchor="end" font-family="{FONT_MONO}" font-size="10" font-weight="700" fill="{t['accent_cyan']}">{pr_open} ({open_pr_pct:.1f}%)</text>

  <circle cx="722" cy="272" r="4.2" fill="{t['accent_rose']}"/>
  <text x="733" y="275.5" font-family="{FONT_SANS}" font-size="10.5" font-weight="600" fill="{t['text_primary']}">Closed</text>
  <text x="876" y="275.5" text-anchor="end" font-family="{FONT_MONO}" font-size="10" font-weight="700" fill="{t['accent_rose']}">{pr_closed} ({closed_pr_pct:.1f}%)</text>

  <!-- Divider -->
  <line x1="608" y1="302" x2="876" y2="302" stroke="{t['grid']}" stroke-width="1"/>

  <!-- Issues Breakdown Bar -->
  <text x="608" y="325" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.9" fill="{t['text_secondary']}">ISSUES RAISED</text>
  <text x="876" y="325" text-anchor="end" font-family="{FONT_MONO}" font-size="10" font-weight="700" fill="{t['text_primary']}">{issue_total} total</text>
  {''.join(issue_bar_rects)}
  <circle cx="613" cy="364" r="3.6" fill="{t['accent_violet']}"/>
  <text x="622" y="367.5" font-family="{FONT_MONO}" font-size="9.5" fill="{t['text_secondary']}">{issue_open} Open ({issue_open_pct:.0f}%)</text>
  <circle cx="770" cy="364" r="3.6" fill="{t['accent_emerald']}"/>
  <text x="779" y="367.5" font-family="{FONT_MONO}" font-size="9.5" fill="{t['text_secondary']}">{issue_closed} Closed ({issue_closed_pct:.0f}%)</text>

  <!-- Footer -->
  <text x="34" y="405" font-family="{FONT_MONO}" font-size="9" fill="{t['text_muted']}">github.com/{login}</text>
  <text x="886" y="405" text-anchor="end" font-family="{FONT_MONO}" font-size="9" fill="{t['text_muted']}">Updated {html.escape(stats['updated_at'])}</text>
</svg>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Niss54 GitHub profile SVG graphs.")
    parser.add_argument("--login", default="Niss54", help="GitHub username")
    parser.add_argument("--year", type=int, default=datetime.now(timezone.utc).year, help="Calendar year")
    parser.add_argument("--output-dir", default="assets", help="Output directory for generated SVGs")
    parser.add_argument("--input-json", help="Optional pre-fetched GraphQL JSON dump (for local testing)")
    parser.add_argument(
        "--skip-pr-if-restricted",
        action="store_true",
        help="Skip overwriting PR/Issue SVGs if restrictedContributionsCount > 0 (avoids hiding private PRs).",
    )
    args = parser.parse_args()

    if args.input_json:
        raw_bytes = Path(args.input_json).read_bytes()
        enc = "utf-16" if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        payload = json.loads(raw_bytes.decode(enc))
        user = payload["data"]["user"]
        stats = normalize_stats(
            args.login,
            args.year,
            user["contributionsCollection"],
            user["allPRs"]["nodes"],
            user["allIssues"]["nodes"],
        )
    else:
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            print("ERROR: GH_TOKEN or GITHUB_TOKEN environment variable is required.", file=sys.stderr)
            return 1
        stats = fetch_github_stats(args.login, args.year, token)

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Always write contribution timeline SVGs
    for theme in ("dark", "light"):
        (out_dir / f"contrib-graph-{theme}.svg").write_text(
            render_contrib_svg(stats, theme), encoding="utf-8"
        )

    # Write PR & Issues SVGs unless restricted token would hide private counts
    if args.skip_pr_if_restricted and stats["restricted_count"] > 0:
        print(
            f"NOTE: restrictedContributionsCount={stats['restricted_count']}; "
            "skipping PR/Issues overwrite to preserve private-repo totals. "
            "Add a STATS_TOKEN repo secret (scope: repo, read:user) for full auto-updates."
        )
    else:
        for theme in ("dark", "light"):
            (out_dir / f"pr-issues-graph-{theme}.svg").write_text(
                render_pr_issues_svg(stats, theme), encoding="utf-8"
            )

    print(
        f"Generated SVGs for {args.login} ({args.year}): "
        f"{stats['total_contributions']} contributions, "
        f"{stats['pr_total']} PRs ({stats['pr_merged']} merged, {stats['pr_open']} open, {stats['pr_closed']} closed), "
        f"{stats['issue_total']} issues ({stats['issue_open']} open, {stats['issue_closed']} closed)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
