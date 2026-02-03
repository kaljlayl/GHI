"""add_ai_model_version

Revision ID: 24e4d87d8b89
Revises:
Create Date: 2026-02-03 13:43:56.950745

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '24e4d87d8b89'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade database schema."""
    # Add ai_model_version column to signals table
    op.add_column('signals', sa.Column('ai_model_version', sa.String(length=50), nullable=True))


def downgrade() -> None:
    """Downgrade database schema."""
    op.drop_column('signals', 'ai_model_version')
