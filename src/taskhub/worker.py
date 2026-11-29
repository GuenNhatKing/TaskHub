import asyncio
import logging
from datetime import datetime
from typing import ClassVar

from arq import run_worker
from arq.connections import RedisSettings

from taskhub.core.config import settings
from taskhub.services.email_service import EmailService

logger = logging.getLogger(__name__)


async def send_task_assigned_email_job(
    ctx: dict,
    to_email: str,
    assignee_name: str,
    assigner_name: str,
    task_title: str,
    project_name: str,
    due_date: datetime | None = None,
) -> None:
    """Tác vụ nền được ARQ Worker gọi từ hàng đợi Redis."""
    email_service = EmailService()
    await email_service.send_task_assigned_email(
        to_email=to_email,
        assignee_name=assignee_name,
        assigner_name=assigner_name,
        task_title=task_title,
        project_name=project_name,
        due_date=due_date,
    )


class WorkerSettings:
    functions: ClassVar[list] = [send_task_assigned_email_job]
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    max_tries = 3  # Tự động thử lại tối đa 3 lần nếu gửi mail thất bại
    retry_delay = 10  # Đợi 10 giây trước khi thử lại


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    run_worker(WorkerSettings)


if __name__ == "__main__":
    main()
