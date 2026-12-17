from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import get_session
from app.models import Customer
from app.security import customer_id_from_key, verify_api_key

bearer = HTTPBearer(auto_error=False)


async def authenticate_customer(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Customer:
    unauthorized = HTTPException(
        status_code=401, detail="Invalid API key", headers={"WWW-Authenticate": "Bearer"}
    )
    if credentials is None:
        raise unauthorized
    customer_id = customer_id_from_key(credentials.credentials)
    if customer_id is None:
        raise unauthorized
    settings: Settings = request.app.state.settings
    if settings.api_key_pepper is None:
        raise HTTPException(status_code=503, detail="Authentication is not configured")
    customer = await session.get(Customer, customer_id)
    # Also compare a dummy digest for an unknown key ID; never return the hash.
    expected = customer.api_key_hash if customer else "0" * 64
    valid = verify_api_key(credentials.credentials, expected, settings.api_key_pepper)
    if customer is None or not valid:
        raise unauthorized
    return customer
