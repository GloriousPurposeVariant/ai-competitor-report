import logging
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.delivery_state import DeliveryState as State
from app.delivery_state import transition_delivery
from app.gmail_config import GmailConfiguration, gmail_configuration
from app.gmail_errors import GmailError
from app.gmail_message import build_message
from app.google_client import GoogleClient
from app.models import Analysis, EmailConnection, EmailDelivery
from app.token_protection import TokenProtectionError, open_token, seal_token

logger = logging.getLogger(__name__)
Factory = async_sessionmaker[AsyncSession]


async def _invalidate_connection(factory: Factory, connection: EmailConnection) -> None:
    async with factory.begin() as session:
        await session.execute(
            update(EmailConnection)
            .where(
                EmailConnection.id == connection.id,
                EmailConnection.customer_id == connection.customer_id,
                EmailConnection.status == "active",
                EmailConnection.encrypted_refresh_token == connection.encrypted_refresh_token,
            )
            .values(status="error", encrypted_refresh_token="")
        )


async def _send(
    factory: Factory, config: GmailConfiguration, delivery_id: UUID, customer_id: UUID
) -> str:
    async with factory() as session:
        delivery = await session.scalar(
            select(EmailDelivery).where(
                EmailDelivery.id == delivery_id, EmailDelivery.customer_id == customer_id
            )
        )
        if delivery is None or delivery.status != State.SENDING:
            raise GmailError("email_auth_failed")
        connection = await session.scalar(
            select(EmailConnection).where(
                EmailConnection.id == delivery.connection_id,
                EmailConnection.customer_id == customer_id,
                EmailConnection.status == "active",
            )
        )
        analysis = await session.scalar(
            select(Analysis).where(
                Analysis.id == delivery.analysis_id, Analysis.customer_id == customer_id
            )
        )
    if connection is None or connection.google_subject is None:
        raise GmailError("email_auth_failed")
    if (
        analysis is None
        or analysis.status != "completed"
        or not analysis.report_markdown
        or not analysis.report_html
    ):
        raise GmailError("email_report_not_ready")
    if (
        delivery.sender_email.casefold() != connection.sender_email.casefold()
        or delivery.recipient_email != analysis.recipient_email
    ):
        raise GmailError("email_auth_failed")
    client = GoogleClient(config)
    try:
        refresh_token = open_token(
            connection.encrypted_refresh_token, config.encryption_key, customer_id, "gmail_refresh"
        )
        tokens = await client.refresh(refresh_token)
        identity = await client.identity(tokens.access_token)
        if (
            identity.sub != connection.google_subject
            or identity.email.casefold() != connection.sender_email.casefold()
        ):
            raise GmailError("email_auth_failed")
    except TokenProtectionError:
        await _invalidate_connection(factory, connection)
        raise GmailError("email_auth_failed") from None
    except GmailError as error:
        if error.code == "email_auth_failed":
            await _invalidate_connection(factory, connection)
        raise
    async with factory.begin() as session:
        # A reconnect creates a different row. Never switch credentials mid-delivery.
        active = await session.scalar(
            select(EmailConnection.id)
            .where(
                EmailConnection.id == connection.id,
                EmailConnection.customer_id == customer_id,
                EmailConnection.status == "active",
                EmailConnection.encrypted_refresh_token == connection.encrypted_refresh_token,
            )
            .with_for_update()
        )
        if active is None:
            raise GmailError("email_connection_required")
        if tokens.refresh_token is not None:
            connection.encrypted_refresh_token = seal_token(
                tokens.refresh_token, config.encryption_key, customer_id, "gmail_refresh"
            )
            await session.execute(
                update(EmailConnection)
                .where(
                    EmailConnection.id == connection.id, EmailConnection.customer_id == customer_id
                )
                .values(encrypted_refresh_token=connection.encrypted_refresh_token)
            )
    company = analysis.input.get("company", {})
    company_name = str(company.get("name", "Report")) if isinstance(company, dict) else "Report"
    raw = build_message(
        delivery.id,
        delivery.sender_email,
        analysis.recipient_email,
        company_name,
        analysis.report_markdown,
        analysis.report_html,
    )
    try:
        return await client.send(tokens.access_token, raw)
    except GmailError as error:
        if error.code == "email_auth_failed":
            await _invalidate_connection(factory, connection)
        raise
    except Exception:
        # Any unexpected failure after entering send may still have delivered mail.
        raise GmailError("email_delivery_unknown") from None


async def _record_failure(
    factory: Factory, delivery_id: UUID, customer_id: UUID, code: str
) -> None:
    async with factory.begin() as session:
        await transition_delivery(
            session, delivery_id, customer_id, State.SENDING, State.FAILED, error_code=code
        )


async def send_delivery(
    factory: Factory, settings: Settings, delivery_id: UUID, customer_id: UUID
) -> None:
    try:
        async with factory.begin() as session:
            if not await transition_delivery(
                session, delivery_id, customer_id, State.QUEUED, State.SENDING
            ):
                return
        try:
            message_id = await _send(
                factory, gmail_configuration(settings), delivery_id, customer_id
            )
        except GmailError as error:
            await _record_failure(factory, delivery_id, customer_id, error.code)
            return
        except (SQLAlchemyError, OSError):
            raise
        except Exception:
            await _record_failure(factory, delivery_id, customer_id, "email_provider_unavailable")
            return
        async with factory.begin() as session:
            await transition_delivery(
                session, delivery_id, customer_id, State.SENDING, State.SENT, message_id=message_id
            )
    except (SQLAlchemyError, OSError):
        # No provider retry on storage failure: the reaper records an unknown outcome.
        logger.error("delivery_storage_error", extra={"delivery_id": str(delivery_id)})
