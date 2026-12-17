from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth import authenticate_customer
from app.models import Customer

router = APIRouter(tags=["customer"])


class CustomerIdentity(BaseModel):
    id: UUID
    name: str
    created_at: datetime


@router.get("/me", response_model=CustomerIdentity)
async def current_customer(
    customer: Annotated[Customer, Depends(authenticate_customer)],
) -> CustomerIdentity:
    return CustomerIdentity(id=customer.id, name=customer.name, created_at=customer.created_at)
