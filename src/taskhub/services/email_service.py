import logging
from datetime import datetime
from email.message import EmailMessage

import aiosmtplib

from taskhub.core.config import settings

logger = logging.getLogger(__name__)


class EmailService:
    async def send_task_assigned_email(
        self,
        to_email: str,
        assignee_name: str,
        assigner_name: str,
        task_title: str,
        project_name: str,
        due_date: datetime | None = None,
    ) -> None:
        due_str = (
            due_date.strftime("%d/%m/%Y %H:%M UTC") if due_date else "Không giới hạn"
        )
        subject = f"[TaskHub] Bạn được giao nhiệm vụ mới: {task_title}"
        body = (
            f"Xin chào {assignee_name},\n\n"
            f'{assigner_name} vừa giao cho bạn nhiệm vụ "{task_title}" '
            f'trong dự án "{project_name}".\n'
            f"Hạn hoàn thành: {due_str}\n\n"
            f"Vui lòng truy cập TaskHub để xem chi tiết."
        )

        if not settings.SMTP_HOST:
            logger.info(
                "[MOCK EMAIL] To: %s | Subject: %s\n%s",
                to_email,
                subject,
                body,
            )
            return

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.SMTP_FROM_EMAIL
        msg["To"] = to_email
        msg.set_content(body)

        await aiosmtplib.send(
            msg,
            hostname=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USER or None,
            password=settings.SMTP_PASSWORD or None,
            start_tls=settings.SMTP_TLS,
            timeout=10,
        )
