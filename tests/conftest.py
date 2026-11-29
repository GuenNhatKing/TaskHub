pytest_plugins = [
    "tests.fixture.api_client",
    "tests.fixture.active_user",
    "tests.fixture.inactive_user",
    "tests.fixture.db_engine",
    "tests.fixture.db_session",
    "tests.fixture.db_session_factory",
    "tests.fixture.other_user",
    "tests.fixture.fake_redis",
    "tests.fixture.mock_arq_pool",
]
