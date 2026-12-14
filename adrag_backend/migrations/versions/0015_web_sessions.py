"""Store revocable browser sessions."""

from alembic import op

revision = "0015_web_sessions"
down_revision = "0014_department_manager_role"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE tb_web_sessions (
            session_digest CHAR(64) PRIMARY KEY,
            user_id VARCHAR(50) NOT NULL REFERENCES tb_users(user_id) ON DELETE CASCADE,
            access_token TEXT NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.create_index("ix_tb_web_sessions_expires_at", "tb_web_sessions", ["expires_at"])
    op.create_index("ix_tb_web_sessions_user_id", "tb_web_sessions", ["user_id"])


def downgrade() -> None:
    op.drop_table("tb_web_sessions")
