import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime

from arq import ArqRedis
from redis import RedisError
from redis.asyncio import Redis
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from taskhub.core.constants import (
    DEFAULT_PAGE,
    DEFAULT_PAGE_SIZE,
    INITIAL_TASKS_CACHE_VERSION,
    TASKS_CACHE_TTL_SECONDS,
)
from taskhub.core.enums import Priority, TaskStatus, WorkspaceMemberRole
from taskhub.core.messages import ErrorMessage
from taskhub.exceptions import NotFoundException
from taskhub.exceptions.bad_request_ex import BadRequestException
from taskhub.models import Task, User
from taskhub.models.project import Project
from taskhub.models.workspace_member import WorkspaceMember
from taskhub.repos.task import TaskRepository
from taskhub.repos.workspace_member import WorkspaceMemberRepository
from taskhub.schemas.task import (
    TaskCreateRequest,
    TaskListResponse,
    TaskResponse,
    TaskUpdateRequest,
)
from taskhub.services.project_service import ProjectService
from taskhub.services.user_service import UserService
from taskhub.services.workspace_service import WorkspaceService

logger = logging.getLogger(__name__)


class TaskService:
    def __init__(
        self,
        db: AsyncSession,
        project_service: ProjectService,
        workspace_service: WorkspaceService,
        user_service: UserService,
        redis: Redis,
        arq_pool: ArqRedis,
    ):
        self.db = db
        self.task_repository = TaskRepository(db)
        self.workspace_member_repository = WorkspaceMemberRepository(db)
        self.project_service = project_service
        self.workspace_service = workspace_service
        self.user_service = user_service
        self.redis = redis
        self.arq_pool = arq_pool

    @staticmethod
    def _project_version_key(project_id: uuid.UUID) -> str:
        return f"tasks:project:{project_id}:version"

    async def _get_project_tasks_version(self, project_id: uuid.UUID) -> int:
        try:
            version = await self.redis.get(self._project_version_key(project_id))
            return int(version) if version is not None else INITIAL_TASKS_CACHE_VERSION
        except (RedisError, ValueError) as exc:
            logger.warning(
                "Lấy cache version thất bại cho project %s: %s", project_id, exc
            )
            return 1

    @staticmethod
    def _build_tasks_cache_key(
        project_id: uuid.UUID,
        version: int,
        status: TaskStatus | None,
        priority: Priority | None,
        assignee_id: uuid.UUID | None,
        search: str | None,
        page: int,
        page_size: int,
    ) -> str:
        # Biến từ điển Python (dict) thành chuỗi (str) để băm
        raw_params = json.dumps(
            {
                "status": status.value if status else None,
                "priority": priority.value if priority else None,
                "assignee_id": str(assignee_id) if assignee_id else None,
                "search": search.strip().lower() if search else None,
                "page": page,
                "page_size": page_size,
            },
            sort_keys=True,
        )
        params_hash = hashlib.sha256(raw_params.encode()).hexdigest()[:16]
        return f"tasks:project:{project_id}:v{version}:{params_hash}"

    async def _invalidate_project_tasks_cache(self, project_id: uuid.UUID) -> None:
        try:
            await self.redis.incr(self._project_version_key(project_id))
        except RedisError as exc:
            logger.warning(
                "Tăng cache version thất bại cho project %s: %s", project_id, exc
            )

    async def _enqueue_task_assigned_email(
        self,
        *,
        task: Task,
        project_name: str,
        old_assignee_id: uuid.UUID | None,
        current_user_id: uuid.UUID,
        assigner_name: str,
    ) -> None:
        if (
            task.assignee_id is None
            or task.assignee_id == old_assignee_id
            or task.assignee_id == current_user_id
        ):
            return

        try:
            assignee = await self.user_service.get_user(task.assignee_id)
            await self.arq_pool.enqueue_job(
                "send_task_assigned_email_job",
                to_email=assignee.email,
                assignee_name=assignee.full_name,
                assigner_name=assigner_name,
                task_title=task.title,
                project_name=project_name,
                due_date=task.due_date,
            )
        except RedisError:
            logger.exception(
                "Không thể đẩy job gửi email thông báo giao task %s vào Redis",
                task.id,
            )

    async def get_task_context(
        self,
        task_id: uuid.UUID,
        user: User,
        allowed_roles: list[WorkspaceMemberRole] | None = None,
        error_message: str | None = None,
        require_active: bool = True,
    ) -> tuple[Task, Project, WorkspaceMember]:
        task = await self.get_task(task_id)
        project = await self.project_service.get_project(task.project_id)

        role_kwargs: dict = {
            "user_id": user.id,
            "workspace_id": project.workspace_id,
        }
        if allowed_roles is not None:
            role_kwargs["allowed_roles"] = allowed_roles
        if error_message is not None:
            role_kwargs["error_message"] = error_message

        member = await self.workspace_service.ensure_workspace_role(**role_kwargs)

        if require_active:
            self.project_service.ensure_project_active(project)

        return task, project, member

    async def get_task(self, task_id: uuid.UUID) -> Task:
        task = await self.task_repository.get_by_id(task_id)
        if task is None:
            raise NotFoundException(
                find_by="id",
                value=task_id,
                message=ErrorMessage.TASK_NOT_FOUND,
            )
        return task

    def validate_due_date(self, due_date: datetime | None) -> None:
        if due_date is None:
            return

        now = datetime.now(UTC)

        if due_date <= now:
            raise BadRequestException(message=ErrorMessage.INVALID_DUE_DATE)

    async def validate_assignee_in_workspace(
        self,
        workspace_id: uuid.UUID,
        assignee_id: uuid.UUID | None,
    ) -> None:
        if assignee_id is None:
            return
        member = await self.workspace_member_repository.get_by_id(
            (workspace_id, assignee_id)
        )
        if member is None:
            raise BadRequestException(message=ErrorMessage.ASSIGNEE_NOT_IN_WORKSPACE)

    async def create_task(
        self,
        project_id: uuid.UUID,
        current_user: User,
        create_request: TaskCreateRequest,
    ) -> Task:
        project = await self.project_service.get_project(project_id)

        await self.workspace_service.ensure_workspace_role(
            user_id=current_user.id,
            workspace_id=project.workspace_id,
            allowed_roles=[WorkspaceMemberRole.OWNER, WorkspaceMemberRole.EDITOR],
            error_message=ErrorMessage.WORKSPACE_EDITOR_REQUIRED,
        )
        self.project_service.ensure_project_active(project)
        self.validate_due_date(create_request.due_date)

        await self.validate_assignee_in_workspace(
            workspace_id=project.workspace_id,
            assignee_id=create_request.assignee_id,
        )

        # Lấy sẵn dữ liệu trước khi commit để tránh object bị expire sau commit
        project_name = project.name
        assigner_name = current_user.full_name
        current_user_id = current_user.id

        task_dict = {
            "project_id": project.id,
            "assignee_id": create_request.assignee_id,
            "title": create_request.title,
            "description": create_request.description,
            "priority": create_request.priority,
            "due_date": create_request.due_date,
            "created_by": current_user_id,
        }

        try:
            task = await self.task_repository.create(task_dict)
            await self.db.commit()
            await self.db.refresh(task)
        except SQLAlchemyError:
            await self.db.rollback()
            raise

        await self._invalidate_project_tasks_cache(project_id)

        await self._enqueue_task_assigned_email(
            task=task,
            project_name=project_name,
            old_assignee_id=None,
            current_user_id=current_user_id,
            assigner_name=assigner_name,
        )

        return task

    async def get_project_tasks(
        self,
        project_id: uuid.UUID,
        current_user: User,
        status: TaskStatus | None = None,
        priority: Priority | None = None,
        assignee_id: uuid.UUID | None = None,
        search: str | None = None,
        page: int = DEFAULT_PAGE,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> TaskListResponse:
        project = await self.project_service.get_project(project_id)

        # Kiểm tra current_user là thành viên workspace
        await self.workspace_service.ensure_workspace_role(
            user_id=current_user.id,
            workspace_id=project.workspace_id,
        )

        version = await self._get_project_tasks_version(project.id)
        cache_key = self._build_tasks_cache_key(
            project_id=project.id,
            version=version,
            status=status,
            priority=priority,
            assignee_id=assignee_id,
            search=search,
            page=page,
            page_size=page_size,
        )

        # Kiểm tra Cache Hit
        try:
            cached_json = await self.redis.get(cache_key)
            if cached_json is not None:
                return TaskListResponse.model_validate_json(cached_json)
        except RedisError as exc:
            logger.warning("Đọc cache Redis thất bại (%s): %s", cache_key, exc)

        # Cache Miss -> Query DB
        page_result = await self.task_repository.get_by_project_id(
            project_id=project.id,
            page=page,
            page_size=page_size,
            status=status,
            priority=priority,
            assignee_id=assignee_id,
            search=search,
        )

        response_data = TaskListResponse(
            items=[TaskResponse.model_validate(item) for item in page_result.items],
            total=page_result.total,
            page=page_result.page,
            page_size=page_result.page_size,
            total_pages=page_result.total_pages,
        )

        try:
            await self.redis.set(
                cache_key,
                response_data.model_dump_json(),
                ex=TASKS_CACHE_TTL_SECONDS,
            )
        except RedisError as exc:
            logger.warning("Ghi cache Redis thất bại (%s): %s", cache_key, exc)

        return response_data

    async def get_task_detail(
        self,
        task_id: uuid.UUID,
        current_user: User,
    ) -> Task:
        task = await self.get_task(task_id)
        project = await self.project_service.get_project(task.project_id)

        await self.workspace_service.ensure_workspace_role(
            user_id=current_user.id,
            workspace_id=project.workspace_id,
        )
        return task

    async def update_task(
        self,
        task_id: uuid.UUID,
        current_user: User,
        update_request: TaskUpdateRequest,
    ) -> Task:
        task = await self.get_task(task_id)
        project = await self.project_service.get_project(task.project_id)

        await self.workspace_service.ensure_workspace_role(
            user_id=current_user.id,
            workspace_id=project.workspace_id,
            allowed_roles=[WorkspaceMemberRole.OWNER, WorkspaceMemberRole.EDITOR],
            error_message=ErrorMessage.WORKSPACE_EDITOR_REQUIRED,
        )
        self.project_service.ensure_project_active(project)

        update_dict = update_request.model_dump(exclude_unset=True)
        if not update_dict:
            return task

        if "due_date" in update_dict:
            self.validate_due_date(update_dict["due_date"])

        if "assignee_id" in update_dict and update_dict["assignee_id"] is not None:
            await self.validate_assignee_in_workspace(
                workspace_id=project.workspace_id,
                assignee_id=update_dict["assignee_id"],
            )

        # Lấy sẵn dữ liệu trước khi commit
        old_assignee_id = task.assignee_id
        project_name = project.name
        assigner_name = current_user.full_name
        current_user_id = current_user.id

        task = await self.task_repository.update(task, update_dict)

        try:
            await self.db.commit()
            await self.db.refresh(task)
        except SQLAlchemyError:
            await self.db.rollback()
            raise

        await self._invalidate_project_tasks_cache(task.project_id)

        await self._enqueue_task_assigned_email(
            task=task,
            project_name=project_name,
            old_assignee_id=old_assignee_id,
            current_user_id=current_user_id,
            assigner_name=assigner_name,
        )
        return task

    async def delete_task(
        self,
        task_id: uuid.UUID,
        current_user: User,
    ) -> None:
        task = await self.get_task(task_id)
        project = await self.project_service.get_project(task.project_id)

        await self.workspace_service.ensure_workspace_role(
            user_id=current_user.id,
            workspace_id=project.workspace_id,
            allowed_roles=[WorkspaceMemberRole.OWNER, WorkspaceMemberRole.EDITOR],
            error_message=ErrorMessage.WORKSPACE_EDITOR_REQUIRED,
        )
        self.project_service.ensure_project_active(project)

        await self.task_repository.delete(task)

        try:
            await self.db.commit()
        except SQLAlchemyError:
            await self.db.rollback()
            raise

        # Invalidate cache sau khi xóa task thành công
        await self._invalidate_project_tasks_cache(task.project_id)
