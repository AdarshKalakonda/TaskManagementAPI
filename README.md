# Task Management API

A lightweight REST API for managing tasks, built with FastAPI. It supports full CRUD operations on tasks with status filtering and an interactive Swagger UI.

## Tech Stack

- **FastAPI** — web framework and routing
- **Pydantic** — data validation and serialization
- **Uvicorn** — ASGI server

## Setup

```bash
# 1. Clone the repository (or open the project folder)
git clone <your-repo-url>
cd TaskManagementAPI

# 2. Create a virtual environment
python -m venv venv

# 3. Activate it
venv\Scripts\activate        # Windows
source venv/bin/activate     # macOS / Linux

# 4. Install dependencies
pip install -r requirements.txt

# 5. Run the server
uvicorn main:app --reload
```

The API will be available at `http://localhost:8000`.

## Running with Docker

Prerequisites: Docker Desktop installed and running.

```bash
# First run
cp .env.example .env
# Edit .env and set a real SECRET_KEY
docker compose up --build

# Subsequent runs (image already built)
docker compose up

# Run in the background
docker compose up -d
docker compose logs -f api

# Run the test suite inside the container
docker compose run --rm api pytest test_main.py -v

# Stop everything
docker compose down
```

API available at: http://localhost:8000
Swagger UI at:    http://localhost:8000/docs

## API Endpoints

| Method | Endpoint          | Description                         | Status Code |
|--------|-------------------|-------------------------------------|-------------|
| GET    | `/tasks`          | List all tasks (optional `?status=`)| 200         |
| POST   | `/tasks`          | Create a new task                   | 201         |
| GET    | `/tasks/{task_id}`| Get a single task by ID             | 200 / 404   |
| PUT    | `/tasks/{task_id}`| Partially update a task             | 200 / 404   |
| DELETE | `/tasks/{task_id}`| Delete a task                       | 200 / 404   |

## Example: Create a Task

`POST /tasks`

```json
{
  "title": "Learn FastAPI",
  "description": "Build a sample API",
  "status": "todo"
}
```

## Swagger UI

Once the server is running, open the interactive API docs at:

```
http://localhost:8000/docs
```

## Valid Status Values

- `todo`
- `in_progress`
- `done`
