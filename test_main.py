"""Pytest suite for the Task Management API."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from database import get_session
from main import app, Task, TaskStatus, User
from auth import get_password_hash


@pytest.fixture(name="session")
def session_fixture():
    """Provide a fresh in-memory SQLite session for each test."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture(name="raw_client")
def raw_client_fixture(session: Session):
    """Unauthenticated TestClient — used only to test 401 responses."""
    def get_session_override():
        yield session
    app.dependency_overrides[get_session] = get_session_override
    yield TestClient(app, raise_server_exceptions=True)
    app.dependency_overrides.clear()


@pytest.fixture(name="client")
def client_fixture(session: Session):
    """Authenticated TestClient — registers a test user, fetches a JWT,
    sets the Authorization header, then seeds 3 tasks."""
    def get_session_override():
        yield session
    app.dependency_overrides[get_session] = get_session_override

    base_client = TestClient(app, raise_server_exceptions=True)

    # Register test user and log in
    base_client.post("/auth/register", json={
        "username": "testuser",
        "password": "testpass123",
    })
    token_response = base_client.post("/auth/token", data={
        "username": "testuser",
        "password": "testpass123",
    })
    token = token_response.json()["access_token"]
    base_client.headers = {
        **base_client.headers,
        "Authorization": f"Bearer {token}",
    }

    # Seed 3 tasks directly via session (unchanged from before)
    seeds = [
        Task(title="Learn FastAPI", description="Build a sample API",
             status=TaskStatus.todo),
        Task(title="Write Tests", description="Add pytest coverage",
             status=TaskStatus.in_progress),
        Task(title="Deploy API", description="Push to production",
             status=TaskStatus.done),
    ]
    for task in seeds:
        session.add(task)
    session.commit()

    yield base_client
    app.dependency_overrides.clear()


class TestCreateTask:
    """POST /tasks behaviour."""

    def test_create_task_success(self, client):
        """A valid POST returns 201 with the new task and assigned id 4."""
        resp = client.post(
            "/tasks",
            json={"title": "New Task", "description": "Test desc", "status": "todo"},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["id"] == 4
        assert body["title"] == "New Task"
        assert body["description"] == "Test desc"
        assert body["status"] == "todo"
        assert body["due_date"] is None

    def test_create_task_with_due_date(self, client):
        """Create a task with an explicit due_date and verify it is stored."""
        response = client.post("/tasks", json={
            "title": "Dated Task",
            "description": "Has a deadline",
            "status": "todo",
            "due_date": "2025-12-31"
        })
        assert response.status_code == 201
        assert response.json()["due_date"] == "2025-12-31"

    def test_update_task_due_date(self, client):
        """Patch only due_date; other fields must be unchanged."""
        response = client.put("/tasks/1", json={"due_date": "2025-06-01"})
        assert response.status_code == 200
        data = response.json()
        assert data["due_date"] == "2025-06-01"
        assert data["title"] == "Learn FastAPI"   # unchanged

    def test_create_task_default_fields_preserved(self, client):
        """Creating a task increases the total task count to 4."""
        client.post(
            "/tasks",
            json={"title": "Another", "description": "desc", "status": "todo"},
        )
        resp = client.get("/tasks")
        assert resp.status_code == 200
        assert len(resp.json()) == 4

    def test_create_task_invalid_status(self, client):
        """An unknown status value is rejected with 422."""
        resp = client.post(
            "/tasks",
            json={"title": "Bad", "description": "desc", "status": "invalid_value"},
        )
        assert resp.status_code == 422

    def test_create_task_empty_title(self, client):
        """An empty title violates min_length=1 and returns 422."""
        resp = client.post(
            "/tasks",
            json={"title": "", "description": "desc", "status": "todo"},
        )
        assert resp.status_code == 422

    def test_create_task_title_too_long(self, client):
        """A title over 100 chars violates max_length=100 and returns 422."""
        resp = client.post(
            "/tasks",
            json={"title": "x" * 101, "description": "desc", "status": "todo"},
        )
        assert resp.status_code == 422

    def test_create_task_description_too_long(self, client):
        """A description over 500 chars violates max_length=500 and returns 422."""
        resp = client.post(
            "/tasks",
            json={"title": "Title", "description": "x" * 501, "status": "todo"},
        )
        assert resp.status_code == 422

    def test_create_task_missing_required_field(self, client):
        """An empty body is missing required fields and returns 422."""
        resp = client.post("/tasks", json={})
        assert resp.status_code == 422


class TestGetTasks:
    """GET /tasks listing and filtering behaviour."""

    def test_get_all_tasks_returns_seeded_data(self, client):
        """GET /tasks returns the three seeded tasks."""
        resp = client.get("/tasks")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body) == 3
        titles = {task["title"] for task in body}
        assert titles == {"Learn FastAPI", "Write Tests", "Deploy API"}

    def test_filter_by_status_done(self, client):
        """Filtering by status=done returns only done tasks (at least one)."""
        resp = client.get("/tasks?status=done")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body) >= 1
        assert all(task["status"] == "done" for task in body)

    def test_filter_by_status_todo(self, client):
        """Filtering by status=todo returns only todo tasks."""
        resp = client.get("/tasks?status=todo")
        assert resp.status_code == 200
        assert all(task["status"] == "todo" for task in resp.json())

    def test_filter_by_status_in_progress(self, client):
        """Filtering by status=in_progress returns only in_progress tasks."""
        resp = client.get("/tasks?status=in_progress")
        assert resp.status_code == 200
        assert all(task["status"] == "in_progress" for task in resp.json())

    def test_filter_by_status_no_matches(self, client):
        """Filtering with no matching tasks returns an empty list."""
        for task in client.get("/tasks").json():
            client.delete(f"/tasks/{task['id']}")
        client.post(
            "/tasks",
            json={"title": "Only Todo", "description": "desc", "status": "todo"},
        )
        resp = client.get("/tasks?status=done")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_filter_invalid_status_value(self, client):
        """An invalid status query value returns 422."""
        resp = client.get("/tasks?status=not_a_real_status")
        assert resp.status_code == 422


class TestGetTaskById:
    """GET /tasks/{id} behaviour."""

    def test_get_task_by_id_success(self, client):
        """Fetching an existing id returns that task."""
        resp = client.get("/tasks/1")
        assert resp.status_code == 200
        body = resp.json()
        assert body["id"] == 1
        assert body["title"] == "Learn FastAPI"

    def test_get_task_by_id_not_found(self, client):
        """Fetching a missing id returns 404 with the expected detail."""
        resp = client.get("/tasks/9999")
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Task not found"

    def test_get_task_by_id_after_create(self, client):
        """A freshly created task can be fetched by its returned id."""
        created = client.post(
            "/tasks",
            json={"title": "Fresh", "description": "new desc", "status": "in_progress"},
        ).json()
        resp = client.get(f"/tasks/{created['id']}")
        assert resp.status_code == 200
        assert resp.json() == created


class TestUpdateTask:
    """PUT /tasks/{id} behaviour."""

    def test_update_task_full(self, client):
        """Updating all fields changes title, description, and status."""
        resp = client.put(
            "/tasks/1",
            json={"title": "Changed", "description": "new desc", "status": "done"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["title"] == "Changed"
        assert body["description"] == "new desc"
        assert body["status"] == "done"

    def test_update_task_partial_status_only(self, client):
        """Updating only status leaves title and description untouched."""
        resp = client.put("/tasks/1", json={"status": "done"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "done"
        assert body["title"] == "Learn FastAPI"
        assert body["description"] == "Build a sample API"

    def test_update_task_partial_title_only(self, client):
        """Updating only title leaves description and status untouched."""
        resp = client.put("/tasks/2", json={"title": "Updated Title"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["title"] == "Updated Title"
        assert body["description"] == "Add pytest coverage"
        assert body["status"] == "in_progress"

    def test_update_task_not_found(self, client):
        """Updating a missing id returns 404 with the expected detail."""
        resp = client.put("/tasks/9999", json={"status": "done"})
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Task not found"

    def test_update_task_invalid_status(self, client):
        """Updating with an invalid status returns 422."""
        resp = client.put("/tasks/1", json={"status": "not_valid"})
        assert resp.status_code == 422


class TestDeleteTask:
    """DELETE /tasks/{id} behaviour."""

    def test_delete_task_success(self, client):
        """Deleting an existing task returns 200 with a message."""
        resp = client.delete("/tasks/1")
        assert resp.status_code == 200
        assert "message" in resp.json()

    def test_delete_task_then_get_returns_404(self, client):
        """A deleted task can no longer be fetched."""
        client.delete("/tasks/1")
        resp = client.get("/tasks/1")
        assert resp.status_code == 404

    def test_delete_task_then_list_shrinks(self, client):
        """Deleting a task reduces the list length to 2."""
        client.delete("/tasks/1")
        resp = client.get("/tasks")
        assert resp.status_code == 200
        assert len(resp.json()) == 2

    def test_delete_task_not_found(self, client):
        """Deleting a missing id returns 404 with the expected detail."""
        resp = client.delete("/tasks/9999")
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Task not found"

    def test_delete_same_task_twice(self, client):
        """Deleting the same task twice succeeds then 404s."""
        assert client.delete("/tasks/1").status_code == 200
        assert client.delete("/tasks/1").status_code == 404


class TestAuth:

    def test_register_success(self, raw_client):
        """Register a new user and receive 201 with id, username, is_active."""
        response = raw_client.post("/auth/register", json={
            "username": "newuser", "password": "password123",
        })
        assert response.status_code == 201
        data = response.json()
        assert data["username"] == "newuser"
        assert data["is_active"] is True
        assert "hashed_password" not in data

    def test_register_duplicate_username(self, raw_client):
        """Registering the same username twice returns 400."""
        raw_client.post("/auth/register", json={
            "username": "dupeuser", "password": "password123",
        })
        response = raw_client.post("/auth/register", json={
            "username": "dupeuser", "password": "differentpass",
        })
        assert response.status_code == 400
        assert response.json()["detail"] == "Username already registered"

    def test_register_password_too_short(self, raw_client):
        """Passwords under 6 characters are rejected with 422."""
        response = raw_client.post("/auth/register", json={
            "username": "shortpass", "password": "abc",
        })
        assert response.status_code == 422

    def test_login_success(self, raw_client):
        """Valid credentials return an access_token with token_type bearer."""
        raw_client.post("/auth/register", json={
            "username": "loginuser", "password": "mypassword",
        })
        response = raw_client.post("/auth/token", data={
            "username": "loginuser", "password": "mypassword",
        })
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    def test_login_wrong_password(self, raw_client):
        """Correct username but wrong password returns 401."""
        raw_client.post("/auth/register", json={
            "username": "wrongpass", "password": "correctpass",
        })
        response = raw_client.post("/auth/token", data={
            "username": "wrongpass", "password": "notcorrect",
        })
        assert response.status_code == 401

    def test_login_nonexistent_user(self, raw_client):
        """Logging in as a user that does not exist returns 401."""
        response = raw_client.post("/auth/token", data={
            "username": "ghost", "password": "doesnotexist",
        })
        assert response.status_code == 401


class TestUnauthorized:

    def test_get_tasks_no_token(self, raw_client):
        """GET /tasks without a token returns 401."""
        assert raw_client.get("/tasks").status_code == 401

    def test_create_task_no_token(self, raw_client):
        """POST /tasks without a token returns 401."""
        response = raw_client.post("/tasks", json={
            "title": "Sneaky", "description": "No auth", "status": "todo",
        })
        assert response.status_code == 401

    def test_get_task_by_id_no_token(self, raw_client):
        """GET /tasks/{id} without a token returns 401."""
        assert raw_client.get("/tasks/1").status_code == 401

    def test_update_task_no_token(self, raw_client):
        """PUT /tasks/{id} without a token returns 401."""
        response = raw_client.put("/tasks/1", json={"status": "done"})
        assert response.status_code == 401

    def test_delete_task_no_token(self, raw_client):
        """DELETE /tasks/{id} without a token returns 401."""
        assert raw_client.delete("/tasks/1").status_code == 401
