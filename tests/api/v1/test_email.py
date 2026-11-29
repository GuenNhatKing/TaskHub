from datetime import UTC, datetime
from unittest.mock import AsyncMock

import aiosmtplib

from taskhub.core.config import settings
from taskhub.core.enums import WorkspaceMemberRole
from taskhub.worker import send_task_assigned_email_job
from tests.api.v1.constants import TASKS_URL, WORKSPACES_URL
from tests.api.v1.get_auth_credentials import get_auth_headers
from tests.api.v1.test_task import (
    _create_sample_project,
    _create_sample_task,
    _create_sample_workspace,
)


async def test_assign_task_enqueues_email_job(
    api_client,
    active_user,
    other_user,
    mock_arq_pool,
):
    """Giao task cho thành viên khác -> phải đẩy job gửi email vào hàng đợi ARQ."""
    headers = await get_auth_headers(api_client, active_user)
    ws = await _create_sample_workspace(api_client, headers)
    project = await _create_sample_project(api_client, headers, ws["id"])
    task = await _create_sample_task(
        api_client, headers, project["id"], "Task cần giao"
    )

    # Thêm other_user vào workspace
    await api_client.post(
        f"{WORKSPACES_URL}/{ws['id']}/members",
        headers=headers,
        json={
            "user_id": str(other_user["id"]),
            "role": WorkspaceMemberRole.EDITOR.value,
        },
    )

    # Reset lịch sử gọi mock trước khi thực hiện hành động assign
    mock_arq_pool.enqueue_job.reset_mock()

    # Giao task cho other_user
    res = await api_client.patch(
        f"{TASKS_URL}/{task['id']}/assign",
        headers=headers,
        json={"assignee_id": str(other_user["id"])},
    )
    assert res.status_code == 200

    # Kiểm tra enqueue_job được gọi đúng 1 lần với chính xác tên hàm và thông tin người nhận
    mock_arq_pool.enqueue_job.assert_awaited_once()
    args, kwargs = mock_arq_pool.enqueue_job.call_args
    assert args[0] == "send_task_assigned_email_job"
    assert kwargs["to_email"] == other_user["email"]
    assert kwargs["assignee_name"] == other_user["full_name"]
    assert kwargs["assigner_name"] == active_user["full_name"]
    assert kwargs["task_title"] == "Task cần giao"


async def test_assign_task_to_self_does_not_enqueue_email(
    api_client,
    active_user,
    mock_arq_pool,
):
    """Tự giao task cho chính mình -> không gửi email thông báo."""
    headers = await get_auth_headers(api_client, active_user)
    ws = await _create_sample_workspace(api_client, headers)
    project = await _create_sample_project(api_client, headers, ws["id"])
    task = await _create_sample_task(api_client, headers, project["id"], "Task tự làm")

    mock_arq_pool.enqueue_job.reset_mock()

    res = await api_client.patch(
        f"{TASKS_URL}/{task['id']}/assign",
        headers=headers,
        json={"assignee_id": str(active_user["id"])},
    )
    assert res.status_code == 200
    mock_arq_pool.enqueue_job.assert_not_awaited()


async def test_worker_send_email_via_smtp(monkeypatch):
    """Khi có cấu hình SMTP_HOST -> Worker gọi aiosmtplib.send với đúng nội dung."""
    monkeypatch.setattr(settings, "SMTP_HOST", "://example.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "noreply@taskhub.local")
    monkeypatch.setattr(settings, "SMTP_USER", "user")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "pass")
    monkeypatch.setattr(settings, "SMTP_TLS", True)

    mock_send = AsyncMock()
    monkeypatch.setattr(aiosmtplib, "send", mock_send)

    due = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    await send_task_assigned_email_job(
        ctx={},
        to_email="dev@example.com",
        assignee_name="Nguyễn Văn A",
        assigner_name="Trần Văn B",
        task_title="Hoàn thiện API Redis",
        project_name="TaskHub Core",
        due_date=due,
    )

    mock_send.assert_awaited_once()
    sent_msg = mock_send.call_args.args[0]
    assert sent_msg["To"] == "dev@example.com"
    assert (
        "[TaskHub] Bạn được giao nhiệm vụ mới: Hoàn thiện API Redis"
        in sent_msg["Subject"]
    )
    assert "Nguyễn Văn A" in sent_msg.get_content()
    assert "01/12/2026 10:00 UTC" in sent_msg.get_content()


async def test_worker_fallback_mock_log_when_no_smtp(monkeypatch, caplog):
    """Khi chưa cấu hình SMTP_HOST -> Ghi log [MOCK EMAIL] thay vì gửi thật."""
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    mock_send = AsyncMock()
    monkeypatch.setattr(aiosmtplib, "send", mock_send)

    with caplog.at_level("INFO"):
        await send_task_assigned_email_job(
            ctx={},
            to_email="dev@example.com",
            assignee_name="Nguyễn Văn A",
            assigner_name="Trần Văn B",
            task_title="Task Local",
            project_name="TaskHub",
        )

    mock_send.assert_not_awaited()
    assert "[MOCK EMAIL] To: dev@example.com" in caplog.text
