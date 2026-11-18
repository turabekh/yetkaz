from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, Request


async def get_session(request: Request) -> AsyncIterator[Any]:
    async with request.app.state.unit_of_work() as session:
        yield session


# AI-CONTEXT: keep scope="function" so commit runs before the response, not after a 200.
DbSession = Annotated[Any, Depends(get_session, scope="function")]
