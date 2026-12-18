from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import SecretStr
from sqlalchemy import delete, select, update

from app.analyses import Owner, Session
from app.connection_schemas import ConnectionDetail, GmailStart
from app.gmail_config import gmail_configuration
from app.gmail_errors import GmailError
from app.google_client import GoogleClient, authorization_url
from app.models import Customer, EmailConnection
from app.models.customer import GmailOAuthState
from app.oauth_state import (
    STATE_TTL_SECONDS,
    InvalidOAuthState,
    create_pkce,
    create_state,
    read_state,
)
from app.token_protection import TokenProtectionError, open_token, seal_token

router = APIRouter(tags=["connections"])
PRIVATE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def gmail_http_error(error: GmailError, status: int = 400) -> HTTPException:
    return HTTPException(
        status_code=503 if error.code == "gmail_not_configured" else status,
        detail={"error_code": error.code, "message": str(error)},
        headers=PRIVATE_HEADERS,
    )


@router.get("/connections")
async def list_connections(
    customer: Owner, session: Session, response: Response
) -> list[ConnectionDetail]:
    response.headers.update(PRIVATE_HEADERS)
    records = await session.scalars(
        select(EmailConnection)
        .where(EmailConnection.customer_id == customer.id)
        .order_by(EmailConnection.created_at.desc(), EmailConnection.id)
    )
    return [ConnectionDetail.model_validate(record) for record in records]


@router.get("/connections/gmail/start")
async def gmail_start(
    request: Request, response: Response, customer: Owner, session: Session
) -> GmailStart:
    try:
        config = gmail_configuration(request.app.state.settings)
    except GmailError as error:
        raise gmail_http_error(error) from None
    response.headers.update(PRIVATE_HEADERS)
    await session.scalar(select(Customer.id).where(Customer.id == customer.id).with_for_update())
    await session.execute(delete(GmailOAuthState).where(GmailOAuthState.customer_id == customer.id))
    attempt_id = uuid4()
    verifier, challenge = create_pkce()
    state = create_state(customer.id, attempt_id, config.state_secret)
    session.add(
        GmailOAuthState(
            id=attempt_id,
            customer_id=customer.id,
            encrypted_code_verifier=seal_token(
                verifier, config.encryption_key, customer.id, "gmail_pkce"
            ),
            expires_at=datetime.now(UTC) + timedelta(seconds=STATE_TTL_SECONDS),
        )
    )
    await session.commit()
    return GmailStart(
        authorization_url=authorization_url(config, state, challenge), expires_in=STATE_TTL_SECONDS
    )


@router.get("/oauth/google/callback")
async def gmail_callback(
    request: Request,
    response: Response,
    session: Session,
    state: Annotated[str, Query(max_length=2048)] = "",
    code: Annotated[str, Query(max_length=8192)] = "",
    error: Annotated[str, Query(max_length=256)] = "",
) -> ConnectionDetail:
    response.headers.update(PRIVATE_HEADERS)
    try:
        config = gmail_configuration(request.app.state.settings)
        try:
            claims = read_state(state, config.state_secret)
        except InvalidOAuthState:
            raise GmailError("oauth_invalid_state") from None
        verifier_ciphertext = await session.scalar(
            delete(GmailOAuthState)
            .where(
                GmailOAuthState.id == claims.attempt_id,
                GmailOAuthState.customer_id == claims.customer_id,
                GmailOAuthState.expires_at > datetime.now(UTC),
            )
            .returning(GmailOAuthState.encrypted_code_verifier)
        )
        # Consume before network I/O; failures require a fresh start link.
        await session.commit()
        if verifier_ciphertext is None:
            raise GmailError("oauth_invalid_state")
        if error:
            raise GmailError("oauth_denied")
        if not code:
            raise GmailError("oauth_exchange_failed")
        verifier = open_token(
            verifier_ciphertext, config.encryption_key, claims.customer_id, "gmail_pkce"
        )
        client = GoogleClient(config)
        tokens = await client.exchange(SecretStr(code), verifier)
        identity = await client.identity(tokens.access_token)
        if tokens.refresh_token is None:
            raise GmailError("oauth_refresh_missing")
        await session.scalar(
            select(Customer.id).where(Customer.id == claims.customer_id).with_for_update()
        )
        await session.execute(
            update(EmailConnection)
            .where(
                EmailConnection.customer_id == claims.customer_id,
                EmailConnection.status == "active",
            )
            .values(status="revoked", encrypted_refresh_token="")
        )
        connection = EmailConnection(
            customer_id=claims.customer_id,
            sender_email=str(identity.email),
            google_subject=identity.sub,
            encrypted_refresh_token=seal_token(
                tokens.refresh_token, config.encryption_key, claims.customer_id, "gmail_refresh"
            ),
        )
        session.add(connection)
        await session.commit()
        return ConnectionDetail.model_validate(connection)
    except TokenProtectionError:
        raise gmail_http_error(GmailError("oauth_invalid_state")) from None
    except GmailError as failure:
        raise gmail_http_error(failure) from None


@router.delete("/connections/{connection_id}", status_code=204)
async def disconnect(connection_id: UUID, customer: Owner, session: Session) -> Response:
    await session.scalar(select(Customer.id).where(Customer.id == customer.id).with_for_update())
    connection = await session.scalar(
        select(EmailConnection).where(
            EmailConnection.id == connection_id, EmailConnection.customer_id == customer.id
        )
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="Connection not found", headers=PRIVATE_HEADERS)
    connection.status = "revoked"
    connection.encrypted_refresh_token = ""
    await session.execute(delete(GmailOAuthState).where(GmailOAuthState.customer_id == customer.id))
    await session.commit()
    return Response(status_code=204, headers=PRIVATE_HEADERS)
