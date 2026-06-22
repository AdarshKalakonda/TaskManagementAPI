"""Task Management REST API built with FastAPI and SQLModel."""

from contextlib import asynccontextmanager
from datetime import date, timedelta
from enum import Enum
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlmodel import Field, Session, SQLModel, select

from database import create_db_and_tables, engine, get_session
from auth import (
    get_current_user,
    get_password_hash,
    verify_password,
    create_access_token,
    ACCESS_TOKEN_EXPIRE_MINUTES,
)


class TaskStatus(str, Enum):
    """Allowed lifecycle states for a task."""

    todo = "todo"
    in_progress = "in_progress"
    done = "done"


class TaskBase(SQLModel):
    """Shared task fields with validation."""

    title: str = Field(min_length=1, max_length=100)
    description: str = Field(max_length=500)
    status: TaskStatus = TaskStatus.todo


class Task(TaskBase, table=True):
    """Database table model for a task."""

    id: Optional[int] = Field(default=None, primary_key=True)
    due_date: Optional[date] = Field(default=None)


class TaskCreate(TaskBase):
    """Payload for creating a task, optionally including a due date."""

    due_date: Optional[date] = None


class TaskUpdate(SQLModel):
    """Payload for partial updates; every field is optional."""

    title: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    status: Optional[TaskStatus] = None
    due_date: Optional[date] = None


class TaskResponse(TaskBase):
    """Task representation returned to clients."""

    id: int
    due_date: Optional[date] = None


class User(SQLModel, table=True):
    """Database table model for a registered user."""

    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True, min_length=3, max_length=50)
    hashed_password: str
    is_active: bool = Field(default=True)


class UserCreate(SQLModel):
    """Payload for registering a new user."""

    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=6)


class UserResponse(SQLModel):
    """User representation returned to clients (no password)."""

    id: int
    username: str
    is_active: bool


class Token(SQLModel):
    """JWT access token response."""

    access_token: str
    token_type: str


def seed_data() -> None:
    """Pre-populate the store with example tasks, skipping if already seeded."""

    with Session(engine) as session:
        existing = session.exec(select(Task)).first()
        if existing:
            return
        seeds = [
            Task(title="Learn FastAPI", description="Build a sample API", status=TaskStatus.todo),
            Task(title="Write Tests", description="Add pytest coverage", status=TaskStatus.in_progress),
            Task(title="Deploy API", description="Push to production", status=TaskStatus.done),
        ]
        for task in seeds:
            session.add(task)
        session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create tables and seed example data on startup."""

    create_db_and_tables()
    seed_data()
    yield


app = FastAPI(title="Task Management API", version="1.0.0", lifespan=lifespan)


@app.post("/auth/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(user: UserCreate, session: Session = Depends(get_session)):
    """Register a new user account."""
    existing = session.exec(
        select(User).where(User.username == user.username)
    ).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already registered",
        )
    db_user = User(
        username=user.username,
        hashed_password=get_password_hash(user.password),
    )
    session.add(db_user)
    session.commit()
    session.refresh(db_user)
    return db_user


@app.post("/auth/token", response_model=Token)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    session: Session = Depends(get_session),
):
    """Authenticate with username + password; receive a JWT."""
    user = session.exec(
        select(User).where(User.username == form_data.username)
    ).first()
    if not user or not verify_password(
        form_data.password, user.hashed_password
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(
        data={"sub": user.username},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return {"access_token": access_token, "token_type": "bearer"}


@app.get("/tasks", response_model=list[TaskResponse])
def list_tasks(
    status: Optional[TaskStatus] = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[Task]:
    """Return all tasks, optionally filtered by status."""

    statement = select(Task)
    if status is not None:
        statement = statement.where(Task.status == status)
    return session.exec(statement).all()


@app.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    task: TaskCreate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Task:
    """Create a new task and return it with its assigned ID."""

    db_task = Task.model_validate(task)
    session.add(db_task)
    session.commit()
    session.refresh(db_task)
    return db_task


@app.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Task:
    """Return a single task by ID, or 404 if it does not exist."""

    db_task = session.get(Task, task_id)
    if not db_task:
        raise HTTPException(status_code=404, detail="Task not found")
    return db_task


@app.put("/tasks/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: int,
    task_update: TaskUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Task:
    """Partially update a task, changing only the provided fields."""

    db_task = session.get(Task, task_id)
    if not db_task:
        raise HTTPException(status_code=404, detail="Task not found")
    task_data = task_update.model_dump(exclude_unset=True)
    for key, value in task_data.items():
        setattr(db_task, key, value)
    session.add(db_task)
    session.commit()
    session.refresh(db_task)
    return db_task


@app.delete("/tasks/{task_id}")
def delete_task(
    task_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Delete a task by ID, or 404 if it does not exist."""

    db_task = session.get(Task, task_id)
    if not db_task:
        raise HTTPException(status_code=404, detail="Task not found")
    session.delete(db_task)
    session.commit()
    return {"message": "Task deleted successfully"}
