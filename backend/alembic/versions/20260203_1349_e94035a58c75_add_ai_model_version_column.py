"""add_ai_model_version_column

Revision ID: e94035a58c75
Revises: 24e4d87d8b89
Create Date: 2026-02-03 13:49:43.682080

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'e94035a58c75'
down_revision: Union[str, None] = '24e4d87d8b89'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade database schema."""
    # Add ai_model_version column to signals table
    op.add_column('signals', sa.Column('ai_model_version', sa.String(length=50), nullable=True))


def downgrade() -> None:
    """Downgrade database schema."""
    # Remove ai_model_version column from signals table
    op.drop_column('signals', 'ai_model_version')
