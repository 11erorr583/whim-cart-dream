"""Initial identity and preferences schema."""
from alembic import op
import sqlalchemy as sa

revision = "0001_identity"
down_revision = None
branch_labels = None
depends_on = None


def id_column():
    return sa.Column("id", sa.Uuid(), primary_key=True)


def created():
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def updated():
    return sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def owner(unique=False):
    return sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=unique)


def upgrade():
    op.create_table("users", id_column(),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("role", sa.String(16), nullable=False, server_default="shopper"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("email_verified_at", sa.DateTime(timezone=True)),
        created(), updated(),
        sa.CheckConstraint("role IN ('shopper', 'admin')", name="ck_users_role"),
        sa.CheckConstraint("status IN ('pending', 'active', 'disabled')", name="ck_users_status"),
        sa.CheckConstraint("email = lower(trim(email))", name="ck_users_email_normalized"))
    op.create_table("sessions", id_column(), owner(),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        created(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("idle_expires_at <= expires_at AND idle_expires_at > created_at", name="ck_sessions_expiry"))
    op.create_table("identity_tokens", id_column(), owner(),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("purpose", sa.String(24), nullable=False),
        created(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("purpose IN ('verify_email', 'reset_password')", name="ck_identity_tokens_purpose"),
        sa.CheckConstraint("expires_at > created_at", name="ck_identity_tokens_expiry"))
    for table in ("sessions", "identity_tokens"):
        for column in ("user_id", "expires_at"):
            op.create_index(f"ix_{table}_{column}", table, [column])
    op.create_table("user_preferences", id_column(), owner(unique=True),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("locale", sa.String(32), nullable=False, server_default="en"),
        sa.Column("reduced_motion", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("audio_enabled", sa.Boolean(), nullable=False, server_default="false"),
        created(), updated())


def downgrade():
    for table in ("user_preferences", "identity_tokens", "sessions", "users"):
        op.drop_table(table)
