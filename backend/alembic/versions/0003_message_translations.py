"""add message_translations table

Revision ID: 0003_message_translations
Revises: 0002_voice_message_enhancements
Create Date: 2026-12-26 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_message_translations"
down_revision: Union[str, None] = "0002_voice_message_enhancements"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "message_translations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("language_code", sa.String(length=16), nullable=False),
        sa.Column("translated_text", sa.Text(), nullable=True),
        sa.Column("translated_audio_path", sa.String(length=500), nullable=True),
        sa.Column("processing_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("error_details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["message_id"], ["voice_messages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("message_id", "language_code", name="uq_message_translation_msg_lang"),
    )
    op.create_index(op.f("ix_message_translations_id"), "message_translations", ["id"], unique=False)
    op.create_index("ix_message_translations_msg_id", "message_translations", ["message_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_message_translations_msg_id", table_name="message_translations")
    op.drop_index(op.f("ix_message_translations_id"), table_name="message_translations")
    op.drop_table("message_translations")
