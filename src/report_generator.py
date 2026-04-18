"""
HTML report generator — Jinja2 template + Plotly trend charts.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import plotly.graph_objects as go
import plotly.io as pio
from jinja2 import Environment, FileSystemLoader

from .models import DORALevel, ScorecardReport, WeeklyTrend

# ---------------------------------------------------------------------------
# Style maps
# ---------------------------------------------------------------------------

LEVEL_COLOR: dict[DORALevel, str] = {
    DORALevel.ELITE:  "#00C851",
    DORALevel.HIGH:   "#4285F4",
    DORALevel.MEDIUM: "#FFBB33",
    DORALevel.LOW:    "#FF4444",
}

LEVEL_LABEL: dict[DORALevel, str] = {
    DORALevel.ELITE:  "Elite",
    DORALevel.HIGH:   "High",
    DORALevel.MEDIUM: "Medium",
    DORALevel.LOW:    "Low",
}

_DARK_BG    = "#1e1e2e"
_DARK_PAPER = "#181825"
_DARK_FONT  = "#cdd6f4"
_GRID_COLOR = "#313244"

_LAYOUT_DEFAULTS = dict(
    plot_bgcolor=_DARK_BG,
    paper_bgcolor=_DARK_PAPER,
    font=dict(color=_DARK_FONT, size=12),
    margin=dict(l=50, r=20, t=40, b=40),
    height=320,
    xaxis=dict(gridcolor=_GRID_COLOR, showgrid=True),
    yaxis=dict(gridcolor=_GRID_COLOR, showgrid=True),
    legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(size=11)),
)


# ---------------------------------------------------------------------------
# Chart builders
# ---------------------------------------------------------------------------

def _plotly_html(fig: go.Figure) -> str:
    return pio.to_html(fig, full_html=False, include_plotlyjs=False)


def deployment_activity_chart(trends: list[WeeklyTrend]) -> str:
    weeks = [t.week_start.strftime("%b %d") for t in trends]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Successful",
        x=weeks,
        y=[t.deployments for t in trends],
        marker_color="#4285F4",
    ))
    fig.add_trace(go.Bar(
        name="Failed",
        x=weeks,
        y=[t.failures for t in trends],
        marker_color="#FF4444",
    ))
    fig.update_layout(
        title="Weekly Deployment Activity",
        barmode="stack",
        xaxis_title="Week",
        yaxis_title="Build Count",
        **_LAYOUT_DEFAULTS,
    )
    return _plotly_html(fig)


def failure_rate_chart(trends: list[WeeklyTrend]) -> str:
    weeks = [t.week_start.strftime("%b %d") for t in trends]
    rates = [round(t.failure_rate * 100, 1) for t in trends]
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=weeks,
        y=rates,
        mode="lines+markers",
        name="Failure Rate %",
        line=dict(color="#FFBB33", width=2),
        marker=dict(size=7),
    ))
    fig.add_hline(y=5,  line_dash="dash", line_color="#00C851", annotation_text="Elite (5%)",  annotation_font_size=10)
    fig.add_hline(y=10, line_dash="dash", line_color="#4285F4", annotation_text="High (10%)",  annotation_font_size=10)
    fig.add_hline(y=15, line_dash="dash", line_color="#FFBB33", annotation_text="Medium (15%)", annotation_font_size=10)
    fig.update_layout(
        title="Weekly Change Failure Rate",
        xaxis_title="Week",
        yaxis_title="Failure Rate (%)",
        **_LAYOUT_DEFAULTS,
    )
    return _plotly_html(fig)


def duration_chart(trends: list[WeeklyTrend]) -> str:
    weeks = [t.week_start.strftime("%b %d") for t in trends]
    durations = [t.avg_duration_hours for t in trends]
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=weeks,
        y=durations,
        mode="lines+markers",
        name="Avg Duration (hrs)",
        line=dict(color="#9b59b6", width=2),
        fill="tozeroy",
        fillcolor="rgba(155,89,182,0.15)",
        marker=dict(size=7),
    ))
    fig.add_hline(y=1,  line_dash="dash", line_color="#00C851", annotation_text="Elite (<1 hr)",  annotation_font_size=10)
    fig.add_hline(y=24, line_dash="dash", line_color="#4285F4", annotation_text="High (<24 hrs)", annotation_font_size=10)
    fig.update_layout(
        title="Weekly Avg Build Duration (Lead Time Proxy)",
        xaxis_title="Week",
        yaxis_title="Hours",
        **_LAYOUT_DEFAULTS,
    )
    return _plotly_html(fig)


# ---------------------------------------------------------------------------
# Report generator
# ---------------------------------------------------------------------------

class ReportGenerator:
    def __init__(self, template_dir: Optional[str] = None):
        if template_dir is None:
            template_dir = str(Path(__file__).parent.parent / "templates")
        self.env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=True,
        )

    def generate_html(self, report: ScorecardReport, output_path: str) -> None:
        """Render the full HTML scorecard and write to *output_path*."""
        trends = report.weekly_trends
        charts = {
            "deployment_chart":   deployment_activity_chart(trends) if trends else "",
            "failure_rate_chart": failure_rate_chart(trends) if trends else "",
            "duration_chart":     duration_chart(trends) if trends else "",
        }

        template = self.env.get_template("report.html.j2")
        html = template.render(
            report=report,
            metrics=report.metrics,
            level_color=LEVEL_COLOR,
            level_label=LEVEL_LABEL,
            generated_at=report.generated_at.strftime("%Y-%m-%d %H:%M UTC"),
            **charts,
        )
        Path(output_path).write_text(html, encoding="utf-8")
