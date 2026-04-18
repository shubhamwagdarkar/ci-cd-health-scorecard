# ci-cd-health-scorecard

Compute **DORA metrics** across Jenkins and GitHub Actions pipelines and generate a scored HTML report.

Four metrics. Two sources. One scorecard.

---

## What It Measures

| DORA Metric | What It Tracks | Elite Threshold |
|-------------|---------------|-----------------|
| **Deployment Frequency** | How often code ships to production | ≥ 1 per day |
| **Lead Time for Changes** | Time from commit to production (build duration proxy) | < 1 hour |
| **Change Failure Rate** | % of deployments that fail | ≤ 5% |
| **Mean Time to Recovery** | Time from failure to next successful deploy | < 1 hour |

Benchmarks follow the **2023 DORA State of DevOps Report** (Elite / High / Medium / Low).

---

## Quick Start

```bash
git clone https://github.com/shubhamwagdarkar/ci-cd-health-scorecard
cd ci-cd-health-scorecard
pip install -r requirements.txt
cp .env.example .env      # fill in your tokens
```

Edit `config/settings.yaml` to point at your Jenkins instance and/or GitHub repos, then:

```bash
# Console scorecard (last 30 days)
python main.py score

# Console + HTML report
python main.py score --output reports/scorecard.html

# Custom window
python main.py score --days 14
```

---

## Configuration

### `config/settings.yaml`

```yaml
jenkins:
  enabled: true
  url: "http://jenkins.example.com"
  username: "admin"
  pipelines:
    - "deploy-production"
    - "release-pipeline"

github_actions:
  enabled: true
  repos:
    - owner: "your-org"
      repo: "your-repo"
      branch: "main"
```

### `.env`

```
JENKINS_URL=http://jenkins.example.com
JENKINS_USER=admin
JENKINS_TOKEN=your-jenkins-api-token

GITHUB_TOKEN=ghp_your_github_pat
```

GitHub Actions: only workflows whose names contain `deploy`, `release`, `publish`, `prod`, or `production` are included (deployment pipelines, not CI test runs).

---

## Output

**Console table:**
```
╭─────────────────────────────────────────────────────────────╮
│  CI/CD Health Scorecard   Last 30 days                       │
│  Overall: Elite                                              │
╰─────────────────────────────────────────────────────────────╯
 DORA Metric               Value        Level    Benchmarks
 Deployment Frequency      1.600/day    Elite    >=1/day | >=1/week
 Lead Time (proxy)         0.4 hrs      Elite    <1hr | <1 day
 Change Failure Rate       8.0%         High     <=5% | <=10%
 Mean Time to Recovery     0.5 hrs      Elite    <1hr | <1 day
```

**HTML report** — dark-themed dashboard with three Plotly charts:
- Weekly deployment activity (stacked bar: successes + failures)
- Weekly change failure rate trend (with DORA threshold lines)
- Weekly avg build duration trend (lead time proxy)

---

## Architecture

```
main.py                    ← Typer CLI
├── src/jenkins_client.py  ← Jenkins JSON API wrapper
├── src/github_client.py   ← GitHub Actions REST API wrapper
├── src/dora_calculator.py ← DORA metric computation + level classification
├── src/report_generator.py← Plotly charts + Jinja2 HTML render
└── src/models.py          ← Pydantic v2 data models
```

---

## Testing

```bash
python -m pytest tests/ -v
```

90 tests covering classifiers, calculator edge cases, API response parsing, and HTML generation. No real network calls — all API interactions are mocked.

---

## Notes on Lead Time

True commit-to-production lead time requires tracking the originating commit timestamp through to deployment. This tool uses **median successful-build duration** as a proxy — a practical approximation that works without source-control integration. The HTML report footer documents this clearly.

For true lead time, integrate with your SCM: record the first commit timestamp in the PR that triggered the deployment, then compute `deploy_timestamp - first_commit_timestamp`.

---

## What I Learned

Implementing DORA from scratch forces you to think carefully about what each metric actually measures. MTTR in particular has a subtle edge case: a failure on pipeline A should only be resolved by the next success on pipeline *A*, not on any other pipeline. Getting that per-pipeline bucketing right is what separates a real MTTR signal from noise. The 2023 State of DevOps Report thresholds also shifted slightly from prior years — Elite now requires ≥ 1 deployment per day rather than multiple times per day, reflecting industry maturation.
