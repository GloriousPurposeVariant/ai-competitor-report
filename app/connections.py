from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import SecretStr
from sqlalchemy import delete, select, update

from app.analyses import Owner, Session
from app.brevo_client import BrevoClient
from app.connection_schemas import BrevoConnectionInput, ConnectionDetail, GmailStart
from app.email_errors import EmailError
from app.email_providers import encryption_key
from app.gmail_config import gmail_configuration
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


def email_http_error(error: EmailError, status: int = 400) -> HTTPException:
    return HTTPException(
        status_code=503
        if error.code in {"gmail_not_configured", "email_not_configured"}
        else status,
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
    except EmailError as error:
        raise email_http_error(error) from None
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
            raise EmailError("oauth_invalid_state") from None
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
            raise EmailError("oauth_invalid_state")
        if error:
            raise EmailError("oauth_denied")
        if not code:
            raise EmailError("oauth_exchange_failed")
        verifier = open_token(
            verifier_ciphertext, config.encryption_key, claims.customer_id, "gmail_pkce"
        )
        client = GoogleClient(config)
        tokens = await client.exchange(SecretStr(code), verifier)
        identity = await client.identity(tokens.access_token)
        if tokens.refresh_token is None:
            raise EmailError("oauth_refresh_missing")
        await session.scalar(
            select(Customer.id).where(Customer.id == claims.customer_id).with_for_update()
        )
        await session.execute(
            update(EmailConnection)
            .where(
                EmailConnection.customer_id == claims.customer_id,
                EmailConnection.status == "active",
            )
            .values(status="revoked", encrypted_credential="")
        )
        connection = EmailConnection(
            customer_id=claims.customer_id,
            sender_email=str(identity.email),
            provider_identity=identity.sub,
            encrypted_credential=seal_token(
                tokens.refresh_token, config.encryption_key, claims.customer_id, "gmail_refresh"
            ),
        )
        session.add(connection)
        await session.commit()
        return ConnectionDetail.model_validate(connection)
    except TokenProtectionError:
        raise email_http_error(EmailError("oauth_invalid_state")) from None
    except EmailError as failure:
        raise email_http_error(failure) from None


@router.post("/connections/brevo", status_code=201)
async def connect_brevo(
    body: BrevoConnectionInput,
    request: Request,
    response: Response,
    customer: Owner,
    session: Session,
) -> ConnectionDetail:
    response.headers.update(PRIVATE_HEADERS)
    try:
        key = encryption_key(request.app.state.settings)
        sender = await BrevoClient().sender(body.api_key, str(body.sender_email))
    except EmailError as error:
        raise email_http_error(error) from None
    await session.scalar(select(Customer.id).where(Customer.id == customer.id).with_for_update())
    await session.execute(delete(GmailOAuthState).where(GmailOAuthState.customer_id == customer.id))
    await session.execute(
        update(EmailConnection)
        .where(EmailConnection.customer_id == customer.id, EmailConnection.status == "active")
        .values(status="revoked", encrypted_credential="")
    )
    connection = EmailConnection(
        customer_id=customer.id,
        provider="brevo",
        sender_email=str(sender.email),
        provider_identity=str(sender.id),
        encrypted_credential=seal_token(body.api_key, key, customer.id, "brevo_api_key"),
    )
    session.add(connection)
    await session.commit()
    return ConnectionDetail.model_validate(connection)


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
    connection.encrypted_credential = ""
    await session.execute(delete(GmailOAuthState).where(GmailOAuthState.customer_id == customer.id))
    await session.commit()
    return Response(status_code=204, headers=PRIVATE_HEADERS)
