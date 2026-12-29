"""Grandfather old paid rights; make each new purchase a single device."""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('purchase', sa.Column('single_device', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.execute(sa.text("UPDATE purchase SET single_device = false WHERE status IN ('paid','refunded') OR stripe_session_id IS NOT NULL"))
    with op.batch_alter_table('device') as batch:
        batch.add_column(sa.Column('purchase_id', sa.String(36), nullable=True))
        batch.create_foreign_key('fk_device_purchase','purchase',['purchase_id'],['id'])
    pred = sa.text('purchase_id IS NOT NULL AND revoked_at IS NULL')
    op.create_index('uq_device_active_purchase','device',['purchase_id'],unique=True,sqlite_where=pred,postgresql_where=pred)
    op.create_table('support_ticket',
        sa.Column('id',sa.String(36),primary_key=True),sa.Column('email',sa.String(320),nullable=False),
        sa.Column('reference',sa.String(36)),sa.Column('details',sa.String(500),nullable=False),
        sa.Column('livemode',sa.Boolean(),nullable=False),sa.Column('status',sa.String(24),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('purchase_id',sa.String(36),sa.ForeignKey('purchase.id')),
        sa.Column('legacy_device_id',sa.String(36),sa.ForeignKey('device.id')),
        sa.Column('code_hash',sa.String(64),unique=True),sa.Column('expires_at',sa.DateTime(timezone=True)),
        sa.Column('issued_by',sa.String(128)),sa.Column('verified_evidence',sa.String(24)),sa.Column('used_at',sa.DateTime(timezone=True)))
    op.create_index('ix_ticket_status_mode','support_ticket',['livemode','status','created_at'])

def downgrade():
    bind = op.get_bind()
    if any(bind.scalar(sa.text(query)) for query in (
        'SELECT count(*) FROM purchase WHERE single_device = true',
        'SELECT count(*) FROM device WHERE purchase_id IS NOT NULL',
        'SELECT count(*) FROM support_ticket',
    )):
        raise RuntimeError('No destructive downgrade of paid access/support data. Use a reviewed backup.')
    op.drop_index('ix_ticket_status_mode', table_name='support_ticket')
    op.drop_table('support_ticket')
    op.drop_index('uq_device_active_purchase', table_name='device')
    with op.batch_alter_table('device') as batch:
        batch.drop_constraint('fk_device_purchase',type_='foreignkey')
        batch.drop_column('purchase_id')
    with op.batch_alter_table('purchase') as batch:
        batch.drop_column('single_device')
