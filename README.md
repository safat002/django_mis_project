# Django MIS Project

Production-ready Django project with Docker, Celery, and Redis.

## Quick Start (Docker)

- Prerequisites: Docker, Docker Compose, and Git installed.
- Copy `.env` and adjust values if needed.

Run:

```
docker compose up --build
```

Services:
- `web`: Gunicorn + Django on `http://localhost:8000`
- `redis`: Redis for cache and Celery
- `celery`: Worker
- `celery-beat`: Scheduler

Useful commands:
- Shell: `docker compose exec web sh`
- Migrate: `docker compose exec web python manage.py migrate`
- Superuser: `docker compose exec web python manage.py createsuperuser`
- Logs: `docker compose logs -f web` (or `celery`, `celery-beat`)

## Local Development (non-Docker)

Using a virtualenv is recommended. Install requirements:

```
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

## Configuration

- Environment variables in `.env` (ignored by Git).
- Static files served by WhiteNoise in Docker.
- Default DB is SQLite for dev. Configure Postgres/MySQL via envs.

## Deploying to Git

1) Initialize Git and commit:

```
git init
git add .
git commit -m "Initial commit: Dockerized Django MIS Project"
git branch -M main
```

2) Create a remote repo (e.g., GitHub/GitLab/Bitbucket) and push:

```
git remote add origin <your-remote-url>
git push -u origin main
```

