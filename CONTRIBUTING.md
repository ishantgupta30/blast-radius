# Contributing to Blast Radius

Thanks for your interest in Blast Radius. This project was built for
"Build with DataHub: The Agent Hackathon" and continues to accept
contributions afterward.

## Development setup

```bash
git clone <this-repo>
cd blast-radius
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in real values for a live DataHub instance
pytest tests/
```

## Making a change

1. Open an issue describing the change, or reference an existing one.
2. Create a branch: `git checkout -b your-change`.
3. Add or update tests in `tests/` for any behavior change — PRs that touch
   `agent/classify.py`, `action/src/diff_parser.py`, or `agent/writeback.py`
   without a corresponding test change will be asked to add one.
4. Run `pytest tests/` and `python scripts/verify.py` locally; both must pass.
5. Keep functions type-hinted and docstringed, matching the existing style.
6. Open a PR describing what changed and why, and link the issue.

## Code of conduct

Be direct, be kind, assume good faith. Disagreements about design are fine
and expected; personal attacks are not tolerated.

## Reporting a security issue

See `SECURITY.md` — do not open a public issue for security reports.
