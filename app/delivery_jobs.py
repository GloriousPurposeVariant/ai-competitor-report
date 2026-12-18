import logging
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.delivery_state import DeliveryState as State
from app.delivery_state import transition_delivery
from app.email_errors import EmailError
from app.email_provider import OutboundEmail
from app.email_providers import encryption_key, provider_for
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
                EmailConnection.encrypted_credential == connection.encrypted_credential,
            )
            .values(status="error", encrypted_credential="")
        )


async def _send(factory: Factory, settings: Settings, delivery_id: UUID, customer_id: UUID) -> str:
    async with factory() as session:
        delivery = await session.scalar(
            select(EmailDelivery).where(
                EmailDelivery.id == delivery_id, EmailDelivery.customer_id == customer_id
            )
        )
        if delivery is None or delivery.status != State.SENDING:
            raise EmailError("email_auth_failed")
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
    if connection is None or connection.provider_identity is None:
        raise EmailError("email_auth_failed")
    if (
        analysis is None
        or analysis.status != "completed"
        or not analysis.report_markdown
        or not analysis.report_html
    ):
        raise EmailError("email_report_not_ready")
    if (
        delivery.sender_email.casefold() != connection.sender_email.casefold()
        or delivery.recipient_email != analysis.recipient_email
    ):
        raise EmailError("email_auth_failed")
    provider = provider_for(connection.provider, settings)
    key = encryption_key(settings)
    try:
        credential = open_token(connection.encrypted_credential, key, customer_id, provider.purpose)
        prepared = await provider.authorize(
            credential, connection.provider_identity, connection.sender_email
        )
    except TokenProtectionError:
        await _invalidate_connection(factory, connection)
        raise EmailError("email_auth_failed") from None
    except EmailError as error:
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
                EmailConnection.encrypted_credential == connection.encrypted_credential,
            )
            .with_for_update()
        )
        if active is None:
            raise EmailError("email_connection_required")
        if prepared.renewed_secret is not None:
            connection.encrypted_credential = seal_token(
                prepared.renewed_secret, key, customer_id, provider.purpose
            )
            await session.execute(
                update(EmailConnection)
                .where(
                    EmailConnection.id == connection.id, EmailConnection.customer_id == customer_id
                )
                .values(encrypted_credential=connection.encrypted_credential)
            )
    company = analysis.input.get("company", {})
    company_name = str(company.get("name", "Report")) if isinstance(company, dict) else "Report"
    message = OutboundEmail(
        delivery.id,
        delivery.sender_email,
        analysis.recipient_email,
        company_name,
        analysis.report_markdown,
        analysis.report_html,
    )
    try:
        return await provider.send(prepared, message)
    except EmailError as error:
        if error.code == "email_auth_failed":
            await _invalidate_connection(factory, connection)
        raise
    except Exception:
        # Any unexpected failure after entering send may still have delivered mail.
        raise EmailError("email_delivery_unknown") from None


async def _record_failure(
    factory: Factory, delivery_id: UUID, customer_id: UUID, code: str
) -> None:
    async with factory.begin() as session:
        changed = await transition_delivery(
            session, delivery_id, customer_id, State.SENDING, State.FAILED, error_code=code
        )
    if changed:
        logger.warning(
            "delivery_failed", extra={"delivery_id": str(delivery_id), "error_code": code}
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
        logger.info("delivery_sending", extra={"delivery_id": str(delivery_id)})
        try:
            message_id = await _send(factory, settings, delivery_id, customer_id)
        except EmailError as error:
            await _record_failure(factory, delivery_id, customer_id, error.code)
            return
        except (SQLAlchemyError, OSError):
            raise
        except Exception:
            await _record_failure(factory, delivery_id, customer_id, "email_provider_unavailable")
            return
        async with factory.begin() as session:
            changed = await transition_delivery(
                session, delivery_id, customer_id, State.SENDING, State.SENT, message_id=message_id
            )
        if changed:
            logger.info("delivery_sent", extra={"delivery_id": str(delivery_id)})
    except (SQLAlchemyError, OSError):
        # No provider retry on storage failure: the reaper records an unknown outcome.
        logger.error("delivery_storage_error", extra={"delivery_id": str(delivery_id)})
