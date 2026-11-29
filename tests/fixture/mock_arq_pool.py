from unittest.mock import AsyncMock

import pytest_asyncio


@pytest_asyncio.fixture(scope="function")
async def mock_arq_pool():
    return AsyncMock()
