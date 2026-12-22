#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Copies ONE member's part of the project into your clone of the GitHub
# repository and commits it in several small commits under YOUR git identity.
# Then push with GitHub Desktop (or `git push`).
#
# Usage (run inside your cloned repository folder):
#   bash /path/to/project/scripts/commit_part.sh <broker|publishers|api|analytics> /path/to/project
#
# Order (pull before running):
#   1) broker      -> Arda    (broker core, app wiring, deployment)
#   2) publishers  -> Moqbel  (market feed, analyst desk, history + alert subscribers)
#   3) api         -> Mariya  (REST API, WebSocket gateway, user interface)
#   4) analytics   -> Emir    (market analytics service, Signals tab)
# ---------------------------------------------------------------------------
set -euo pipefail

PART="${1:-}"; SRC="${2:-}"
if [[ -z "$PART" || -z "$SRC" || ! -f "$SRC/app/main.py" ]]; then
  echo "Usage: bash commit_part.sh <broker|publishers|api|analytics> /path/to/complete/project"; exit 1
fi
if [[ ! -d .git ]]; then echo "Run this inside your cloned repository (the folder with .git)"; exit 1; fi
echo "Committing as: $(git config user.name) <$(git config user.email)>"
git pull --rebase || true

step() {  # step "commit message" file-or-folder ...
  local msg="$1"; shift
  for f in "$@"; do
    if [[ -d "$SRC/$f" ]]; then
      mkdir -p "$f"; cp -R "$SRC/$f/." "$f/"
    else
      mkdir -p "$(dirname "$f")"; cp "$SRC/$f" "$f"
    fi
    git add "$f"
  done
  if git diff --cached --quiet; then echo "  (nothing new for: $msg)"; else git commit -q -m "$msg"; echo "  ✔ $msg"; fi
}

case "$PART" in
  broker)
    step "chore: initialise FastAPI project structure" \
      app/__init__.py requirements.txt requirements-dev.txt .gitignore pytest.ini
    step "feat(broker): add topic validation and wildcard matching (* and #)" \
      app/broker/topics.py
    step "feat(broker): add message envelope with id, sequence and timestamp" \
      app/broker/message.py
    step "feat(broker): add topic-based broker with per-subscriber queues and stats" \
      app/broker/broker.py app/broker/__init__.py
    step "test(broker): add routing, wildcard, back-pressure and isolation tests" \
      tests/__init__.py tests/conftest.py tests/test_broker.py
    step "feat(app): wire publishers, broker and subscribers in application lifespan" \
      app/main.py
    step "chore(deploy): add Render blueprint (single worker web service)" \
      render.yaml
    ;;
  publishers)
    step "feat(publishers): add stock catalogue grouped by sector" \
      app/publishers/catalog.py
    step "feat(publishers): add market feed publisher and analyst desk with circuit breaker" \
      app/publishers/market_feed.py app/publishers/__init__.py
    step "feat(subscribers): add history store subscriber (last value cache)" \
      app/subscribers/history.py
    step "feat(subscribers): add alert service that publishes to alerts.<client_id>" \
      app/subscribers/alerts.py app/subscribers/__init__.py
    step "test(publishers): add publisher, history and alert tests" \
      tests/test_publishers_subscribers.py
    ;;
  api)
    step "feat(api): add request schemas and uniform JSON error handler" \
      app/api/__init__.py app/api/schemas.py app/api/errors.py
    step "feat(api): add REST endpoints for stocks, history, publish, feed, alerts, stats" \
      app/api/routes.py
    step "feat(api): add WebSocket gateway that registers each browser as a subscriber" \
      app/api/ws.py
    step "feat(ui): add user interface (market board, alerts, publisher desk, broker monitor)" \
      static
    step "test(api): add REST and WebSocket end-to-end tests" \
      tests/test_api.py
    step "docs: add README and architecture diagram" \
      README.md docs scripts
    ;;
  analytics)
    step "feat(analytics): add indicator functions (SMA, volatility, trend)" \
      app/analytics/indicators.py
    step "feat(analytics): add analytics service that publishes crossover signals to signals.<sector>.<SYMBOL>" \
      app/analytics/service.py app/analytics/__init__.py
    step "feat(analytics): add read-only analytics endpoints" \
      app/analytics/routes.py
    step "feat(app): register analytics service as a broker subscriber" \
      app/main.py
    step "feat(ui): add Signals tab with signal subscriptions and indicator table" \
      static/signals.js static/index.html static/app.js static/style.css
    step "test(analytics): add indicator, crossover and endpoint tests" \
      tests/test_analytics.py
    step "docs: add analytics component to README, diagram and test results" \
      README.md docs scripts
    ;;
  *) echo "Unknown part '$PART' (use broker, publishers, api or analytics)"; exit 1 ;;
esac

echo
echo "Done. Now push your commits (GitHub Desktop: 'Push origin')."
