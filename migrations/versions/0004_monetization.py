"""Ad-free entitlement, verified payments and passwordless device recovery."""
from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('user_account',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('email',sa.String(320),nullable=False,unique=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('last_login_at',sa.DateTime(timezone=True)),
        sa.CheckConstraint('email = lower(email)',name='ck_user_email_normalized'))
    op.create_table('entitlement',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('user_id',sa.String(36),sa.ForeignKey('user_account.id'),nullable=False),
        sa.Column('type',sa.String(24),nullable=False),sa.Column('status',sa.String(24),nullable=False),
        sa.Column('livemode',sa.Boolean(),nullable=False,server_default=sa.false()),
        sa.Column('provider',sa.String(24),nullable=False),
        sa.Column('provider_payment_id',sa.String(255),nullable=False,unique=True),
        sa.Column('purchased_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('user_id','type','livemode',name='uq_user_entitlement'))
    op.create_table('device',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('user_id',sa.String(36),sa.ForeignKey('user_account.id'),nullable=False),
        sa.Column('token_hash',sa.String(64),nullable=False,unique=True),sa.Column('label',sa.String(80),nullable=False),
        sa.Column('email_verified',sa.Boolean(),nullable=False,server_default=sa.false()),
        sa.Column('livemode',sa.Boolean(),nullable=False,server_default=sa.false()),
        sa.Column('first_seen_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('last_seen_at',sa.DateTime(timezone=True),nullable=False),sa.Column('revoked_at',sa.DateTime(timezone=True)))
    op.create_index('ix_device_user_active','device',['user_id','revoked_at','last_seen_at'])
    op.create_table('purchase',
        sa.Column('id',sa.String(36),primary_key=True),sa.Column('request_key',sa.String(36),nullable=False,unique=True),
        sa.Column('browser_hash',sa.String(64),nullable=False),sa.Column('stripe_session_id',sa.String(255),unique=True),
        sa.Column('payment_id',sa.String(255),unique=True),sa.Column('user_id',sa.String(36),sa.ForeignKey('user_account.id')),
        sa.Column('status',sa.String(24),nullable=False),sa.Column('livemode',sa.Boolean(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('paid_at',sa.DateTime(timezone=True)),
        sa.Column('activation_consumed_at',sa.DateTime(timezone=True)))
    op.create_index('ix_purchase_user_status','purchase',['user_id','status'])
    op.create_table('magic_link',sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('user_id',sa.String(36),sa.ForeignKey('user_account.id'),nullable=False),
        sa.Column('livemode',sa.Boolean(),nullable=False,server_default=sa.false()),
        sa.Column('token_hash',sa.String(64),nullable=False,unique=True),
        sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),sa.Column('used_at',sa.DateTime(timezone=True)))
    op.create_table('payment_event',sa.Column('id',sa.String(255),primary_key=True),
        sa.Column('type',sa.String(80),nullable=False),sa.Column('processed_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('refunded_payment',sa.Column('payment_id',sa.String(255),primary_key=True),
        sa.Column('observed_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('sensitive_rate',sa.Column('key',sa.String(64),primary_key=True),
        sa.Column('count',sa.Integer(),nullable=False),sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_sensitive_rate_expires_at','sensitive_rate',['expires_at'])


def downgrade():
    for table in ['sensitive_rate','refunded_payment','payment_event','magic_link','purchase','device','entitlement','user_account']:
        op.drop_table(table)
