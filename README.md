# TaskHub

TaskHub là hệ thống quản lý công việc được xây dựng bằng **FastAPI** và **Python 3.14+**. Ứng dụng hỗ trợ quản lý workspace, project, task, label và comment, với cơ chế phân quyền dựa trên vai trò (**RBAC**).

## Tính năng

- **Xác thực:** Đăng ký, đăng nhập, làm mới token, đăng xuất và đổi mật khẩu bằng JWT.
- **Workspaces:** Tạo, cập nhật, xóa workspace và quản lý thành viên.
- **Projects:** Tạo và quản lý project trong workspace; hỗ trợ lưu trữ và khôi phục.
- **Tasks:** Tạo, xem, cập nhật, xóa và phân công task; quản lý trạng thái, mức ưu tiên và ngày hết hạn.
- **Labels:** Tạo và quản lý label theo từng project; gắn label vào task.
- **Comments:** Tạo, xem, chỉnh sửa và xóa bình luận trên task.
- **Hồ sơ người dùng:** Xem và cập nhật thông tin cá nhân.
- **Email và tác vụ nền:** Cấu hình gửi email qua SMTP; sử dụng ARQ worker để xử lý tác vụ nền.

## Công nghệ

| Thành phần | Công nghệ |
|---|---|
| Ngôn ngữ | Python 3.14+ |
| Web framework | FastAPI |
| Cơ sở dữ liệu | PostgreSQL |
| ORM | SQLAlchemy (asyncio) |
| Database migration | Alembic |
| Cache và hàng đợi | Redis |
| Background worker | ARQ |
| Container | Docker, Docker Compose |
| Quản lý dependencies | uv |

## Cấu trúc dự án

```text
TaskHub/
├── src/taskhub/
│   ├── api/v1/          # API routes
│   ├── core/            # Cấu hình, dependencies, bảo mật, enums và validators
│   ├── exceptions/      # Các exception tùy chỉnh
│   ├── handlers/        # Exception handlers
│   ├── models/          # SQLAlchemy models
│   ├── repos/           # Repository layer
│   ├── schemas/         # Pydantic schemas
│   ├── services/        # Business logic
│   ├── main.py          # FastAPI application
│   └── worker.py        # ARQ background worker
├── alembic/             # Database migration scripts
├── alembic.ini          # Alembic configuration
├── Dockerfile
├── docker-compose.yml
├── .env.example         # Environment variable template
├── pyproject.toml       # Project metadata và dependencies
├── uv.lock              # Dependency lock file
└── README.md
```

## API

Tất cả endpoint sử dụng tiền tố `/api/v1`. Các endpoint dưới đây được trình bày theo nhóm tài nguyên.

### Auth — `/auth`

| Method | Endpoint | Mô tả |
|---|---|---|
| POST | `/auth/register` | Đăng ký tài khoản |
| POST | `/auth/login` | Đăng nhập và nhận access token, refresh token |
| POST | `/auth/refresh` | Làm mới access token bằng refresh token |
| POST | `/auth/logout` | Đăng xuất và hủy refresh token |
| POST | `/auth/change-password` | Đổi mật khẩu |

### Users — `/users`

| Method | Endpoint | Mô tả |
|---|---|---|
| GET | `/users/me` | Lấy hồ sơ người dùng hiện tại |
| PATCH | `/users/me` | Cập nhật hồ sơ người dùng hiện tại |

### Workspaces — `/workspaces`

| Method | Endpoint | Mô tả |
|---|---|---|
| POST | `/workspaces/` | Tạo workspace |
| GET | `/workspaces/{workspace_id}` | Lấy thông tin workspace |
| PATCH | `/workspaces/{workspace_id}` | Cập nhật workspace |
| DELETE | `/workspaces/{workspace_id}` | Xóa workspace |
| POST | `/workspaces/{workspace_id}/members` | Thêm thành viên vào workspace |
| DELETE | `/workspaces/{workspace_id}/members/{user_id}` | Xóa thành viên khỏi workspace |
| POST | `/workspaces/{workspace_id}/projects` | Tạo project trong workspace |
| GET | `/workspaces/{workspace_id}/projects` | Liệt kê project trong workspace |

### Projects — `/projects`

| Method | Endpoint | Mô tả |
|---|---|---|
| GET | `/projects/{project_id}` | Lấy thông tin project |
| PATCH | `/projects/{project_id}` | Cập nhật project |
| DELETE | `/projects/{project_id}` | Xóa project |
| POST | `/projects/{project_id}/archive` | Lưu trữ project |
| POST | `/projects/{project_id}/unarchive` | Khôi phục project |
| POST | `/projects/{project_id}/labels` | Tạo label trong project |
| GET | `/projects/{project_id}/labels` | Liệt kê label của project |

### Tasks — `/tasks`

| Method | Endpoint | Mô tả |
|---|---|---|
| POST | `/projects/{project_id}/tasks` | Tạo task trong project |
| GET | `/projects/{project_id}/tasks` | Liệt kê task của project, hỗ trợ bộ lọc |
| GET | `/tasks/{task_id}` | Lấy thông tin task |
| PATCH | `/tasks/{task_id}` | Cập nhật task |
| PATCH | `/tasks/{task_id}/assign` | Gán người phụ trách |
| PATCH | `/tasks/{task_id}/status` | Cập nhật trạng thái task |
| DELETE | `/tasks/{task_id}` | Xóa task |
| GET | `/tasks/{task_id}/labels` | Liệt kê label của task |
| POST | `/tasks/{task_id}/labels` | Gắn label vào task |
| DELETE | `/tasks/{task_id}/labels/{label_id}` | Gỡ label khỏi task |
| POST | `/tasks/{task_id}/comments` | Tạo comment cho task |
| GET | `/tasks/{task_id}/comments` | Liệt kê comment của task |

### Labels — `/labels`

| Method | Endpoint | Mô tả |
|---|---|---|
| PATCH | `/labels/{label_id}` | Cập nhật label |
| DELETE | `/labels/{label_id}` | Xóa label |

### Comments — `/comments`

| Method | Endpoint | Mô tả |
|---|---|---|
| PATCH | `/comments/{comment_id}` | Chỉnh sửa comment |
| DELETE | `/comments/{comment_id}` | Xóa comment |

Sau khi khởi động ứng dụng, có thể truy cập tài liệu API tại:

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Cài đặt và chạy

### Yêu cầu

- Python 3.14+
- [uv](https://docs.astral.sh/uv/)
- Docker và Docker Compose (khuyên dùng nếu chạy bằng container)
- PostgreSQL và Redis (nếu chạy thủ công)

### Cách 1: Docker Compose

```bash
# Clone repository
git clone https://github.com/GuenNhatKing/TaskHub.git
cd TaskHub

# Tạo file cấu hình môi trường
cp .env.example .env

# Chỉnh sửa .env theo môi trường của bạn

# Build và khởi động các dịch vụ
docker compose up --build
```

API mặc định có thể truy cập tại `http://localhost:8000`.

### Cách 2: Chạy thủ công

```bash
# Clone repository
git clone https://github.com/GuenNhatKing/TaskHub.git
cd TaskHub

# Tạo và cấu hình file môi trường
cp .env.example .env

# Cài đặt dependencies theo lock file
uv sync --frozen --no-dev

# Chạy database migrations
uv run alembic upgrade head

# Khởi động API server
uv run uvicorn taskhub.main:app --reload
```

Chạy background worker trong một terminal riêng:

```bash
uv run python -m taskhub.worker
```

## Biến môi trường

Tạo file `.env` từ `.env.example`, sau đó cập nhật các giá trị phù hợp với môi trường triển khai.

| Biến | Mô tả | Giá trị mặc định |
|---|---|---|
| `POSTGRES_USER` | Tên người dùng PostgreSQL | `postgres` |
| `POSTGRES_PASSWORD` | Mật khẩu PostgreSQL | `change_me_to_a_strong_password` |
| `POSTGRES_DB` | Tên database | `taskhub` |
| `DATABASE_URL` | URL kết nối PostgreSQL | Chưa thiết lập |
| `REDIS_URL` | URL kết nối Redis | `redis://localhost:6379/0` |
| `JWT_SECRET_KEY` | Secret key dùng để ký JWT | Chưa thiết lập |
| `JWT_ALGORITHM` | Thuật toán ký JWT | `HS256` |
| `JWT_ISSUER` | JWT issuer | Chưa thiết lập |
| `JWT_AUDIENCE` | JWT audience | Chưa thiết lập |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Thời hạn access token (phút) | `15` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Thời hạn refresh token (ngày) | `7` |
| `SMTP_HOST` | Địa chỉ SMTP server | Chưa thiết lập |
| `SMTP_PORT` | Cổng SMTP | `587` |
| `SMTP_USER` | Tài khoản SMTP | Chưa thiết lập |
| `SMTP_PASSWORD` | Mật khẩu SMTP | Chưa thiết lập |
| `SMTP_FROM_EMAIL` | Địa chỉ email người gửi | `noreply@taskhub.local` |
| `SMTP_TLS` | Bật TLS cho SMTP | `true` |

Tạo JWT secret key bằng một trong các lệnh sau:

```bash
openssl rand -hex 32
```

Hoặc:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Tham khảo `.env.example` để xem danh sách biến môi trường đầy đủ mà project đang sử dụng.

## Ví dụ gọi API

Các ví dụ dưới đây giả định API đang chạy tại `http://localhost:8000`.

### Đăng ký

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "full_name": "Nguyen Van A",
    "password": "securepassword123"
  }'
```

### Đăng nhập

```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "password": "securepassword123"
  }'
```

### Làm mới access token

```bash
curl -X POST http://localhost:8000/api/v1/auth/refresh \
  -H "Content-Type: application/json" \
  -d '{
    "refresh_token": "<refresh_token>"
  }'
```

### Đăng xuất

```bash
curl -X POST http://localhost:8000/api/v1/auth/logout \
  -H "Content-Type: application/json" \
  -d '{
    "refresh_token": "<refresh_token>"
  }'
```

### Đổi mật khẩu

```bash
curl -X POST http://localhost:8000/api/v1/auth/change-password \
  -H "Content-Type: application/json" \
  -d '{
    "current_password": "securepassword123",
    "new_password": "newpassword456"
  }'
```

### Tạo workspace

```bash
curl -X POST http://localhost:8000/api/v1/workspaces/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Workspace của tôi"
  }'
```

### Tạo project trong workspace

```bash
curl -X POST http://localhost:8000/api/v1/workspaces/{workspace_id}/projects \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Dự án X",
    "description": "Mô tả dự án"
  }'
```

### Tạo task

```bash
curl -X POST http://localhost:8000/api/v1/projects/{project_id}/tasks \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Hoàn thành đề xuất dự án",
    "description": "Soạn thảo và xem xét đề xuất dự án Q1",
    "priority": "high",
    "due_date": "2026-12-31T23:59:00+07:00"
  }'
```

### Cập nhật trạng thái task

```bash
curl -X PATCH http://localhost:8000/api/v1/tasks/{task_id}/status \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "status": "in_progress"
  }'
```

### Tạo comment cho task

```bash
curl -X POST http://localhost:8000/api/v1/tasks/{task_id}/comments \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "content": "Đây là bình luận mẫu"
  }'
```

## Đóng góp

Mọi đóng góp đều được hoan nghênh. Bạn có thể mở issue để báo lỗi hoặc đề xuất tính năng, hay gửi pull request với phần thay đổi của mình.
