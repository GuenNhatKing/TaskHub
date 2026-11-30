from unittest.mock import AsyncMock

from redis.exceptions import RedisError

from taskhub.core.enums import Priority, TaskStatus, WorkspaceMemberRole
from taskhub.core.redis import get_redis
from taskhub.main import app
from taskhub.repos.task import TaskRepository
from tests.api.v1.constants import PROJECTS_URL, TASKS_URL, WORKSPACES_URL
from tests.api.v1.get_auth_credentials import get_auth_headers
from tests.api.v1.test_project import _create_sample_project
from tests.api.v1.test_task import _create_sample_task
from tests.api.v1.test_workspace import _create_sample_workspace


async def test_get_project_tasks_cache_hit_and_miss(
    api_client,
    active_user,
    fake_redis,
    monkeypatch,
):
    """Cache Miss lần 1 (query DB + lưu Redis) và Cache Hit lần 2 (lấy từ Redis)."""
    headers = await get_auth_headers(api_client, active_user)
    ws = await _create_sample_workspace(api_client, headers)
    project = await _create_sample_project(api_client, headers, ws["id"])
    # _create_sample_task gọi POST -> version tăng lên 1
    await _create_sample_task(api_client, headers, project["id"], "Task 1")

    url = f"{PROJECTS_URL}/{project['id']}/tasks"

    db_call_count = 0
    original_get_by_project_id = TaskRepository.get_by_project_id

    async def spy_get_by_project_id(self, *args, **kwargs):
        nonlocal db_call_count
        db_call_count += 1
        return await original_get_by_project_id(self, *args, **kwargs)

    monkeypatch.setattr(TaskRepository, "get_by_project_id", spy_get_by_project_id)

    # Lần 1 (Cache Miss): Query DB và lưu vào Redis ở version v1 kèm TTL
    res1 = await api_client.get(url, headers=headers)
    assert res1.status_code == 200
    assert db_call_count == 1

    keys = [
        k async for k in fake_redis.scan_iter(f"tasks:project:{project['id']}:v1:*")
    ]
    assert len(keys) == 1
    assert await fake_redis.ttl(keys[0]) > 0

    # Lần 2 (Cache Hit): Trả về kết quả cũ, không gọi xuống DB
    res2 = await api_client.get(url, headers=headers)
    assert res2.status_code == 200
    assert res2.json() == res1.json()
    assert db_call_count == 1


async def test_get_project_tasks_cache_distinct_keys_by_filters(
    api_client,
    active_user,
    fake_redis,
):
    """Các bộ lọc/trang khác nhau sinh ra các cache key riêng biệt trong cùng version."""
    headers = await get_auth_headers(api_client, active_user)
    ws = await _create_sample_workspace(api_client, headers)
    project = await _create_sample_project(api_client, headers, ws["id"])
    await _create_sample_task(
        api_client, headers, project["id"], "High Task", priority=Priority.HIGH.value
    )

    url = f"{PROJECTS_URL}/{project['id']}/tasks"
    pattern = f"tasks:project:{project['id']}:v1:*"

    await api_client.get(url, headers=headers)
    await api_client.get(url, headers=headers, params={"priority": Priority.HIGH.value})
    await api_client.get(url, headers=headers, params={"page": 2, "page_size": 10})

    keys = [k async for k in fake_redis.scan_iter(pattern)]
    assert len(keys) == 3


async def test_cache_invalidated_on_create_task(
    api_client,
    active_user,
    fake_redis,
):
    """Tạo task mới -> tăng version key và lần GET tiếp theo nạp cache ở version mới."""
    headers = await get_auth_headers(api_client, active_user)
    ws = await _create_sample_workspace(api_client, headers)
    project = await _create_sample_project(api_client, headers, ws["id"])
    await _create_sample_task(api_client, headers, project["id"], "Task 1")

    list_url = f"{PROJECTS_URL}/{project['id']}/tasks"
    version_key = f"tasks:project:{project['id']}:version"

    # Nạp cache ban đầu (sau 1 lần POST nên đang ở v1, 1 task)
    res_before = await api_client.get(list_url, headers=headers)
    assert res_before.json()["total"] == 1
    assert await fake_redis.get(version_key) == "1"
    assert (
        len(
            [
                k
                async for k in fake_redis.scan_iter(
                    f"tasks:project:{project['id']}:v1:*"
                )
            ]
        )
        == 1
    )

    # Tạo thêm task mới -> version tăng lên 2
    await _create_sample_task(api_client, headers, project["id"], "Task 2")
    assert await fake_redis.get(version_key) == "2"

    # Gọi lại GET -> cache miss ở v2, query DB và nạp cache mới với 2 task
    res_after = await api_client.get(list_url, headers=headers)
    assert res_after.status_code == 200
    assert res_after.json()["total"] == 2
    assert (
        len(
            [
                k
                async for k in fake_redis.scan_iter(
                    f"tasks:project:{project['id']}:v2:*"
                )
            ]
        )
        == 1
    )


async def test_cache_invalidated_on_update_task(
    api_client,
    active_user,
    other_user,
    fake_redis,
):
    """Cập nhật task (PATCH, /assign, /status) -> tăng version key qua từng bước."""
    headers = await get_auth_headers(api_client, active_user)
    ws = await _create_sample_workspace(api_client, headers)
    project = await _create_sample_project(api_client, headers, ws["id"])
    task = await _create_sample_task(api_client, headers, project["id"], "Old Title")

    await api_client.post(
        f"{WORKSPACES_URL}/{ws['id']}/members",
        headers=headers,
        json={
            "user_id": str(other_user["id"]),
            "role": WorkspaceMemberRole.EDITOR.value,
        },
    )

    list_url = f"{PROJECTS_URL}/{project['id']}/tasks"
    version_key = f"tasks:project:{project['id']}:version"

    # 1. Cập nhật qua PATCH /tasks/{task_id} (v1 -> v2)
    await api_client.get(list_url, headers=headers)
    assert (
        len(
            [
                k
                async for k in fake_redis.scan_iter(
                    f"tasks:project:{project['id']}:v1:*"
                )
            ]
        )
        == 1
    )

    patch_res = await api_client.patch(
        f"{TASKS_URL}/{task['id']}",
        headers=headers,
        json={"title": "New Title", "priority": Priority.HIGH.value},
    )
    assert patch_res.status_code == 200
    assert await fake_redis.get(version_key) == "2"

    # 2. Cập nhật qua PATCH /tasks/{task_id}/assign (v2 -> v3)
    await api_client.get(list_url, headers=headers)
    assert (
        len(
            [
                k
                async for k in fake_redis.scan_iter(
                    f"tasks:project:{project['id']}:v2:*"
                )
            ]
        )
        == 1
    )

    assign_res = await api_client.patch(
        f"{TASKS_URL}/{task['id']}/assign",
        headers=headers,
        json={"assignee_id": str(other_user["id"])},
    )
    assert assign_res.status_code == 200
    assert await fake_redis.get(version_key) == "3"

    # 3. Cập nhật qua PATCH /tasks/{task_id}/status (v3 -> v4)
    await api_client.get(list_url, headers=headers)
    assert (
        len(
            [
                k
                async for k in fake_redis.scan_iter(
                    f"tasks:project:{project['id']}:v3:*"
                )
            ]
        )
        == 1
    )

    status_res = await api_client.patch(
        f"{TASKS_URL}/{task['id']}/status",
        headers=headers,
        json={"status": TaskStatus.DONE.value},
    )
    assert status_res.status_code == 200
    assert await fake_redis.get(version_key) == "4"

    # Kiểm tra dữ liệu trả về ở v4 khớp với toàn bộ thay đổi
    res_after = await api_client.get(list_url, headers=headers)
    item = res_after.json()["items"][0]
    assert item["title"] == "New Title"
    assert item["priority"] == Priority.HIGH
    assert item["assignee_id"] == str(other_user["id"])
    assert item["status"] == TaskStatus.DONE
    assert (
        len(
            [
                k
                async for k in fake_redis.scan_iter(
                    f"tasks:project:{project['id']}:v4:*"
                )
            ]
        )
        == 1
    )


async def test_cache_invalidated_on_delete_task(
    api_client,
    active_user,
    fake_redis,
):
    """Xóa task -> tăng version key và lần GET tiếp theo không còn task đã xóa."""
    headers = await get_auth_headers(api_client, active_user)
    ws = await _create_sample_workspace(api_client, headers)
    project = await _create_sample_project(api_client, headers, ws["id"])
    # Tạo 2 task mẫu -> version tăng 2 lần (lên v2)
    t1 = await _create_sample_task(api_client, headers, project["id"], "Task 1")
    t2 = await _create_sample_task(api_client, headers, project["id"], "Task 2")

    list_url = f"{PROJECTS_URL}/{project['id']}/tasks"
    version_key = f"tasks:project:{project['id']}:version"

    # Nạp cache (v2, 2 task)
    res_before = await api_client.get(list_url, headers=headers)
    assert res_before.json()["total"] == 2
    assert (
        len(
            [
                k
                async for k in fake_redis.scan_iter(
                    f"tasks:project:{project['id']}:v2:*"
                )
            ]
        )
        == 1
    )

    # Xóa t1 -> version tăng lên 3
    del_res = await api_client.delete(f"{TASKS_URL}/{t1['id']}", headers=headers)
    assert del_res.status_code == 204
    assert await fake_redis.get(version_key) == "3"

    # Gọi lại GET -> nạp cache ở v3 chỉ còn t2
    res_after = await api_client.get(list_url, headers=headers)
    assert res_after.status_code == 200
    assert res_after.json()["total"] == 1
    assert res_after.json()["items"][0]["id"] == t2["id"]
    assert (
        len(
            [
                k
                async for k in fake_redis.scan_iter(
                    f"tasks:project:{project['id']}:v3:*"
                )
            ]
        )
        == 1
    )


async def test_cache_invalidation_isolated_between_projects(
    api_client,
    active_user,
    fake_redis,
):
    """Thay đổi task ở Project 1 chỉ tăng version của Project 1, không ảnh hưởng Project 2."""
    headers = await get_auth_headers(api_client, active_user)
    ws = await _create_sample_workspace(api_client, headers)
    p1 = await _create_sample_project(api_client, headers, ws["id"], "Project 1")
    p2 = await _create_sample_project(api_client, headers, ws["id"], "Project 2")

    # Tạo 1 task ở mỗi project -> cả 2 đều đang ở v1
    await _create_sample_task(api_client, headers, p1["id"], "Task P1")
    await _create_sample_task(api_client, headers, p2["id"], "Task P2")

    # Nạp cache cho cả 2 project (đều ở v1)
    await api_client.get(f"{PROJECTS_URL}/{p1['id']}/tasks", headers=headers)
    await api_client.get(f"{PROJECTS_URL}/{p2['id']}/tasks", headers=headers)

    assert (
        len([k async for k in fake_redis.scan_iter(f"tasks:project:{p1['id']}:v1:*")])
        == 1
    )
    assert (
        len([k async for k in fake_redis.scan_iter(f"tasks:project:{p2['id']}:v1:*")])
        == 1
    )

    # Thêm task mới vào p1 -> chỉ version của p1 tăng lên 2, p2 vẫn giữ nguyên ở 1
    await _create_sample_task(api_client, headers, p1["id"], "Another Task P1")

    assert await fake_redis.get(f"tasks:project:{p1['id']}:version") == "2"
    assert await fake_redis.get(f"tasks:project:{p2['id']}:version") == "1"
    assert (
        len([k async for k in fake_redis.scan_iter(f"tasks:project:{p2['id']}:v1:*")])
        == 1
    )


async def test_cache_hit_still_enforces_workspace_permission(
    api_client,
    active_user,
    other_user,
    fake_redis,
):
    """Ngay cả khi dữ liệu đã nằm trong Redis, người ngoài workspace vẫn bị chặn 403."""
    owner_headers = await get_auth_headers(api_client, active_user)
    ws = await _create_sample_workspace(api_client, owner_headers)
    project = await _create_sample_project(api_client, owner_headers, ws["id"])
    await _create_sample_task(api_client, owner_headers, project["id"], "Secret Task")

    list_url = f"{PROJECTS_URL}/{project['id']}/tasks"

    # Owner nạp cache ở v1
    res_owner = await api_client.get(list_url, headers=owner_headers)
    assert res_owner.status_code == 200
    assert (
        len(
            [
                k
                async for k in fake_redis.scan_iter(
                    f"tasks:project:{project['id']}:v1:*"
                )
            ]
        )
        == 1
    )

    # Người không thuộc workspace gọi vào -> vẫn trả 403
    other_headers = await get_auth_headers(api_client, other_user)
    res_other = await api_client.get(list_url, headers=other_headers)
    assert res_other.status_code == 403


async def test_redis_down_fallback_on_read_and_write(
    api_client,
    active_user,
):
    """Giả lập Redis sập -> đọc (GET) và ghi (POST/PATCH/DELETE) vẫn hoạt động bình thường."""
    headers = await get_auth_headers(api_client, active_user)
    ws = await _create_sample_workspace(api_client, headers)
    project = await _create_sample_project(api_client, headers, ws["id"])
    task = await _create_sample_task(api_client, headers, project["id"], "Task 1")

    broken_redis = AsyncMock()
    broken_redis.get.side_effect = RedisError("Connection refused")
    broken_redis.set.side_effect = RedisError("Connection refused")
    broken_redis.incr.side_effect = RedisError("Connection refused")

    previous_override = app.dependency_overrides.get(get_redis)
    app.dependency_overrides[get_redis] = lambda: broken_redis

    try:
        # GET fallback về DB khi get version & get cache đều lỗi
        get_res = await api_client.get(
            f"{PROJECTS_URL}/{project['id']}/tasks",
            headers=headers,
        )
        assert get_res.status_code == 200
        assert get_res.json()["total"] == 1

        # POST, PATCH, DELETE không bị crash khi incr version lỗi
        create_res = await api_client.post(
            f"{PROJECTS_URL}/{project['id']}/tasks",
            headers=headers,
            json={"title": "Task 2"},
        )
        assert create_res.status_code == 201

        patch_res = await api_client.patch(
            f"{TASKS_URL}/{task['id']}",
            headers=headers,
            json={"title": "Task 1 Updated"},
        )
        assert patch_res.status_code == 200

        del_res = await api_client.delete(
            f"{TASKS_URL}/{task['id']}",
            headers=headers,
        )
        assert del_res.status_code == 204
    finally:
        if previous_override is not None:
            app.dependency_overrides[get_redis] = previous_override
        else:
            app.dependency_overrides.pop(get_redis, None)
