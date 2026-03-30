# ─── WDT Makefile ───────────────────────────────────────────────────────

.PHONY: dev prod stop migrate seed test lint clean

# Development: start all services with hot-reload
dev:
	docker compose up -d --build
	@echo "✅  WDT dev environment running"
	@echo "   API:       http://localhost:8000/docs"
	@echo "   Dashboard: http://localhost:8501"
	@echo "   pgAdmin:   http://localhost:5050"

# Production: start with nginx reverse proxy
prod:
	docker compose --profile prod up -d --build
	@echo "✅  WDT production environment running on port 80"

# Stop all containers
stop:
	docker compose --profile prod down

# Run Alembic migrations
migrate:
	docker compose exec api alembic upgrade head

# Run seed data script
seed:
	docker compose exec api python -m data.seed_articles

# Run pytest suite with coverage
test:
	docker compose exec api pytest -v --cov=. --cov-report=term-missing tests/

# Lint with ruff
lint:
	docker compose exec api ruff check .

# Remove volumes and containers
clean:
	docker compose --profile prod down -v --remove-orphans
	@echo "🧹  Cleaned up all WDT containers and volumes"
