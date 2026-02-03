"""add_needs_human_review_column

Revision ID: f1a2b3c4d5e6
Revises: e94035a58c75
Create Date: 2026-02-03 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'f1a2b3c4d5e6'
down_revision: Union[str, None] = 'e94035a58c75'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add needs_human_review column to signals table."""
    op.add_column('signals', sa.Column('needs_human_review', sa.Boolean(), nullable=True, server_default='false'))
    op.create_index('ix_signals_needs_human_review', 'signals', ['needs_human_review'], unique=False)


def downgrade() -> None:
    """Remove needs_human_review column from signals table."""
    op.drop_index('ix_signals_needs_human_review', table_name='signals')
    op.drop_column('signals', 'needs_human_review')
