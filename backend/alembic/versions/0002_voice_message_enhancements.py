"""voice_messages M1/M4/M7 enhancements

Revision ID: 0002_voice_message_enhancements
Revises: 0001_initial_schema
Create Date: 2026-12-26 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0002_voice_message_enhancements"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("voice_messages") as batch_op:
        batch_op.add_column(sa.Column("client_message_id", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("detected_language", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("language_confidence", sa.Float(), nullable=True))
        batch_op.add_column(
            sa.Column("language_corrected_by_user", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(
            sa.Column(
                "delivery_status",
                sa.Enum("pending", "delivered", "read", name="delivery_status_enum"),
                nullable=False,
                server_default="pending",
            )
        )
        batch_op.add_column(
            sa.Column("processing_lock", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(
            sa.Column("failure_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_unique_constraint("uq_voice_messages_client_message_id", ["client_message_id"])
        batch_op.create_index("ix_voice_messages_client_id", ["client_message_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("voice_messages") as batch_op:
        batch_op.drop_index("ix_voice_messages_client_id")
        batch_op.drop_constraint("uq_voice_messages_client_message_id", type_="unique")
        batch_op.drop_column("last_attempt_at")
        batch_op.drop_column("failure_count")
        batch_op.drop_column("processing_lock")
        batch_op.drop_column("delivery_status")
        batch_op.drop_column("language_corrected_by_user")
        batch_op.drop_column("language_confidence")
        batch_op.drop_column("detected_language")
        batch_op.drop_column("client_message_id")
