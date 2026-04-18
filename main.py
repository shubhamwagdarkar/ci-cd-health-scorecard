"""
CI/CD Health Scorecard — CLI entry point.

Usage:
  python main.py score --days 30
  python main.py score --days 30 --output reports/scorecard.html
  python main.py score --config config/settings.yaml --output reports/scorecard.html
"""
from __future__ import annotations

import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import typer
import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.dora_calculator import DORACalculator
from src.github_client import GitHubActionsClient
from src.jenkins_client import JenkinsClient
from src.models import DORALevel, ScorecardReport
from src.report_generator import ReportGenerator

load_dotenv()

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

app = typer.Typer(
    name="ci-cd-health-scorecard",
    help="Compute DORA metrics from Jenkins and GitHub Actions.",
    add_completion=False,
)
console = Console()

_LEVEL_STYLE: dict[DORALevel, str] = {
    DORALevel.ELITE:  "bold green",
    DORALevel.HIGH:   "bold blue",
    DORALevel.MEDIUM: "bold yellow",
    DORALevel.LOW:    "bold red",
}


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def _load_config(path: str) -> dict:
    with open(path) as fh:
        return yaml.safe_load(fh) or {}


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

@app.command()
def score(
    config: str = typer.Option("config/settings.yaml", "--config", "-c", help="Path to settings YAML"),
    days: int = typer.Option(30, "--days", "-d", help="Analysis window in days"),
    output: Optional[str] = typer.Option(None, "--output", "-o", help="Write HTML report to this path"),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Suppress console table"),
) -> None:
    """Fetch CI/CD data and display the DORA scorecard."""
    cfg = _load_config(config)
    all_builds = []
    pipelines_analyzed: list[str] = []

    # ---- Jenkins ----
    jenkins_cfg = cfg.get("jenkins", {})
    if jenkins_cfg.get("enabled", False):
        client = JenkinsClient(
            url=os.getenv("JENKINS_URL", jenkins_cfg.get("url", "")),
            username=os.getenv("JENKINS_USER", jenkins_cfg.get("username", "")),
            token=os.getenv("JENKINS_TOKEN", ""),
        )
        for pipeline in jenkins_cfg.get("pipelines", []):
            try:
                builds = client.get_builds(pipeline)
                all_builds.extend(builds)
                pipelines_analyzed.append(f"jenkins:{pipeline}")
                console.print(f"  [cyan]Jenkins[/cyan] {pipeline}: {len(builds)} builds")
            except Exception as exc:
                console.print(f"  [red]Jenkins {pipeline} failed:[/red] {exc}")

    # ---- GitHub Actions ----
    github_cfg = cfg.get("github_actions", {})
    if github_cfg.get("enabled", False):
        gh = GitHubActionsClient(token=os.getenv("GITHUB_TOKEN", ""))
        for repo_cfg in github_cfg.get("repos", []):
            owner = repo_cfg["owner"]
            repo  = repo_cfg["repo"]
            branch = repo_cfg.get("branch", "main")
            try:
                workflows = gh.get_deploy_workflows(owner, repo)
                if not workflows:
                    console.print(f"  [yellow]GitHub Actions[/yellow] {owner}/{repo}: no deploy workflows found")
                for wf in workflows:
                    runs = gh.get_workflow_runs(owner, repo, wf["id"], branch=branch)
                    all_builds.extend(runs)
                    label = f"gha:{owner}/{repo}@{wf['name']}"
                    pipelines_analyzed.append(label)
                    console.print(f"  [cyan]GitHub Actions[/cyan] {label}: {len(runs)} runs")
            except Exception as exc:
                console.print(f"  [red]GitHub Actions {owner}/{repo} failed:[/red] {exc}")

    if not all_builds:
        console.print("[yellow]No builds fetched. Verify config and credentials.[/yellow]")
        raise typer.Exit(1)

    calc    = DORACalculator(all_builds, period_days=days)
    metrics = calc.calculate()
    trends  = calc.weekly_trends()

    if not quiet:
        _print_scorecard(metrics, pipelines_analyzed)

    if output:
        if not output.endswith(".html"):
            console.print("[red]--output path must end with .html[/red]")
            raise typer.Exit(1)
        report = ScorecardReport(
            generated_at=datetime.now(tz=timezone.utc),
            metrics=metrics,
            weekly_trends=trends,
            pipelines_analyzed=pipelines_analyzed,
            period_days=days,
        )
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        gen = ReportGenerator()
        gen.generate_html(report, output)
        console.print(f"\n[green]HTML report:[/green] {output}")


# ---------------------------------------------------------------------------
# Console scorecard
# ---------------------------------------------------------------------------

def _print_scorecard(metrics, pipelines: list[str]) -> None:
    console.print()
    console.print(
        Panel.fit(
            f"[bold]CI/CD Health Scorecard[/bold]   Last {metrics.period_days} days\n"
            f"Overall: [{_LEVEL_STYLE[metrics.overall_level]}]{metrics.overall_level.value}[/]",
            border_style="cyan",
        )
    )

    table = Table(show_header=True, header_style="bold cyan", border_style="dim")
    table.add_column("DORA Metric",      style="bold", min_width=26)
    table.add_column("Value",             justify="right", min_width=14)
    table.add_column("Level",             justify="center", min_width=10)
    table.add_column("2023 Benchmarks",  style="dim", min_width=34)

    rows = [
        (
            "Deployment Frequency",
            f"{metrics.deployment_frequency_per_day:.3f}/day",
            metrics.deployment_frequency_level,
            "Elite >=1/day  |  High >=1/week  |  Med >=1/mo",
        ),
        (
            "Lead Time (proxy)",
            f"{metrics.median_lead_time_hours:.1f} hrs",
            metrics.lead_time_level,
            "Elite <1 hr   |  High <1 day   |  Med <1 wk",
        ),
        (
            "Change Failure Rate",
            f"{metrics.change_failure_rate * 100:.1f}%",
            metrics.change_failure_rate_level,
            "Elite <=5%    |  High <=10%    |  Med <=15%",
        ),
        (
            "Mean Time to Recovery",
            f"{metrics.median_mttr_hours:.1f} hrs",
            metrics.mttr_level,
            "Elite <1 hr   |  High <1 day   |  Med <1 wk",
        ),
    ]
    for name, value, level, bench in rows:
        table.add_row(
            name,
            value,
            f"[{_LEVEL_STYLE[level]}]{level.value}[/]",
            bench,
        )

    console.print(table)
    console.print(
        f"\n[dim]Builds: {metrics.total_builds} total "
        f"({metrics.successful_builds} success, {metrics.failed_builds} failed)[/dim]"
    )
    if pipelines:
        console.print(f"[dim]Pipelines: {', '.join(pipelines)}[/dim]")
    console.print()


if __name__ == "__main__":
    app()
