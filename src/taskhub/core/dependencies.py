import uuid
from typing import Annotated

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from taskhub.core.config import settings
from taskhub.core.redis import get_redis
from taskhub.core.security import decode_access_token
from taskhub.exceptions.auth_ex import InvalidTokenException
from taskhub.exceptions.not_found_ex import NotFoundException
from taskhub.models.user import User
from taskhub.services import AuthService, UserService
from taskhub.services.comment_service import CommentService
from taskhub.services.label_service import LabelService
from taskhub.services.project_service import ProjectService
from taskhub.services.task_service import TaskService
from taskhub.services.workspace_service import WorkspaceService

from .session import AsyncSessionLocal

security = HTTPBearer()


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


def get_user_service(db: Annotated[AsyncSession, Depends(get_db)]) -> UserService:
    return UserService(db)


def get_auth_service(
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return AuthService(db=db)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    user_services: Annotated[UserService, Depends(get_user_service)],
) -> User:
    token = credentials.credentials
    payload = decode_access_token(token)
    user_id = uuid.UUID(payload["sub"])

    try:
        user = await user_services.get_user(user_id)
    except NotFoundException as exc:
        # Bắt NotFoundException → đổi thành InvalidTokenException (401).
        # User bị khóa → giữ nguyên InactiveUserException (403).
        raise InvalidTokenException() from exc

    if payload["tv"] != user.token_version:
        raise InvalidTokenException()

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_workspace_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    user_services: Annotated[UserService, Depends(get_user_service)],
):
    return WorkspaceService(db=db, user_service=user_services)


def get_project_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    workspace_service: Annotated[WorkspaceService, Depends(get_workspace_service)],
):
    return ProjectService(db=db, workspace_service=workspace_service)


async def get_arq_pool() -> ArqRedis:
    return await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))


def get_task_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    project_service: Annotated[ProjectService, Depends(get_project_service)],
    workspace_service: Annotated[WorkspaceService, Depends(get_workspace_service)],
    redis: Annotated[Redis, Depends(get_redis)],
    user_service: Annotated[UserService, Depends(get_user_service)],
    arq_pool: Annotated[ArqRedis, Depends(get_arq_pool)],
) -> TaskService:
    return TaskService(
        db=db,
        project_service=project_service,
        workspace_service=workspace_service,
        redis=redis,
        user_service=user_service,
        arq_pool=arq_pool,
    )


def get_label_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    project_service: Annotated[ProjectService, Depends(get_project_service)],
    task_service: Annotated[TaskService, Depends(get_task_service)],
    workspace_service: Annotated[WorkspaceService, Depends(get_workspace_service)],
) -> LabelService:
    return LabelService(
        db=db,
        project_service=project_service,
        task_service=task_service,
        workspace_service=workspace_service,
    )


def get_comment_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    task_service: Annotated[TaskService, Depends(get_task_service)],
) -> CommentService:
    return CommentService(
        db=db,
        task_service=task_service,
    )
