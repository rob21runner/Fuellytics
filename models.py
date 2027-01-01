from sqlalchemy import Column, Integer, BigInteger, Float, String, Text, Boolean, ForeignKey, DateTime, JSON, UniqueConstraint, Index, CheckConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from db import Base
from datetime import datetime, timezone

class Station(Base):
    __tablename__ = "stations"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, index=True)
    latitude = Column(Float)
    longitude = Column(Float)
    cp = Column(String)
    ville = Column(String)
    adresse = Column(String)
    services = Column(String)
    horaires = Column(String)
    automate_24_24 = Column(Boolean)
    departement = Column(String)
    region = Column(String)
    official_latitude = Column(Float)
    official_longitude = Column(Float)
    location_source = Column(String, default="government")
    location_confidence = Column(Float)
    brand_name = Column(String)
    brand_source = Column(String)
    brand_confidence = Column(Float)
    brand_updated_at = Column(DateTime(timezone=True))
    station_type = Column(String)
    opening_hours = Column(JSON().with_variant(JSONB, "postgresql"))
    services_data = Column(JSON().with_variant(JSONB, "postgresql"))
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True))
    __table_args__ = (Index("ix_station_bbox", "longitude", "latitude"), Index("ix_station_cp", "cp"),)

class Prix(Base):
    __tablename__ = "prix"

    id = Column(Integer, primary_key=True, index=True)
    station_id = Column(BigInteger, ForeignKey("stations.id"))
    carburant = Column(String)
    valeur = Column(Float)
    date_maj = Column(DateTime(timezone=True), nullable=False)
    releve_timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    __table_args__ = (UniqueConstraint("station_id", "carburant", "valeur", "date_maj", name="uq_price_observation"),
                      Index("ix_price_station_fuel_date", "station_id", "carburant", "date_maj"))

class Rupture(Base):
    __tablename__ = "ruptures"

    id = Column(Integer, primary_key=True, index=True)
    station_id = Column(BigInteger, ForeignKey("stations.id"))
    carburant = Column(String)
    debut = Column(DateTime(timezone=True))
    fin = Column(DateTime(timezone=True), nullable=True)
    type = Column(String)
    last_seen_at = Column(DateTime(timezone=True))
    __table_args__ = (Index("uq_active_rupture", "station_id", "carburant", unique=True,
                            postgresql_where=text("fin IS NULL"), sqlite_where=text("fin IS NULL")),
                      UniqueConstraint("station_id", "carburant", "debut", "type", name="uq_rupture_event"))


class StationFuelCurrent(Base):
    __tablename__ = "station_fuel_current"
    station_id = Column(BigInteger, ForeignKey("stations.id"), primary_key=True)
    fuel_type = Column(String, primary_key=True)
    price = Column(Float)
    price_updated_at = Column(DateTime(timezone=True))
    is_sold = Column(Boolean, nullable=False)
    is_available = Column(Boolean, nullable=False)
    rupture_type = Column(String)
    rupture_started_at = Column(DateTime(timezone=True))
    source_seen_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (Index("ix_current_fuel_available", "fuel_type", "is_available", "station_id"),)


class SyncRun(Base):
    __tablename__ = "sync_run"
    id = Column(Integer, primary_key=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True))
    status = Column(String, nullable=False)
    source_updated_at = Column(DateTime(timezone=True))
    download_ms = Column(Integer, default=0)
    parse_ms = Column(Integer, default=0)
    database_ms = Column(Integer, default=0)
    station_count = Column(Integer, default=0)
    price_count = Column(Integer, default=0)
    rupture_count = Column(Integer, default=0)
    insert_count = Column(Integer, default=0)
    update_count = Column(Integer, default=0)
    error_count = Column(Integer, default=0)
    error_summary = Column(String)

class Interaction(Base):
    __tablename__ = "interactions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, index=True)
    type = Column(String, index=True)  # ex: 'stationClick', 'fuelChange', 'search'
    page = Column(String)
    data = Column(JSON, nullable=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class EnrichmentRun(Base):
    __tablename__ = "enrichment_run"
    id = Column(Integer, primary_key=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True))
    status = Column(String, nullable=False)
    source_url = Column(String)
    source_sha256 = Column(String, nullable=False)
    source_count = Column(Integer)
    excluded_count = Column(Integer)
    station_count = Column(Integer)
    applied_count = Column(Integer)
    decisions = Column(JSON().with_variant(JSONB, "postgresql"))
    error_summary = Column(String)


class EnrichmentMatch(Base):
    __tablename__ = "enrichment_match"
    run_id = Column(Integer, ForeignKey("enrichment_run.id"), primary_key=True)
    station_id = Column(BigInteger, ForeignKey("stations.id"), primary_key=True)
    osm_object_id = Column(String)
    candidate_brand = Column(String)
    latitude = Column(Float)
    longitude = Column(Float)
    confidence = Column(Float)
    distance_m = Column(Float)
    signals = Column(JSON().with_variant(JSONB, "postgresql"))
    decision = Column(String, nullable=False)
    __table_args__ = (Index("ix_enrichment_match_station", "station_id", "run_id"),)


class UserAccount(Base):
    __tablename__ = 'user_account'
    id = Column(String(36), primary_key=True)
    email = Column(String(320), nullable=False, unique=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    last_login_at = Column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint('email = lower(email)', name='ck_user_email_normalized'),)


class Entitlement(Base):
    __tablename__ = 'entitlement'
    id = Column(String(36), primary_key=True)
    user_id = Column(String(36), ForeignKey('user_account.id'), nullable=False)
    type = Column(String(24), nullable=False)
    status = Column(String(24), nullable=False)
    livemode = Column(Boolean, nullable=False, default=False)
    provider = Column(String(24), nullable=False)
    provider_payment_id = Column(String(255), nullable=False, unique=True)
    purchased_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (UniqueConstraint('user_id','type','livemode',name='uq_user_entitlement'),)


class Device(Base):
    __tablename__ = 'device'
    id = Column(String(36), primary_key=True)
    user_id = Column(String(36), ForeignKey('user_account.id'), nullable=False)
    purchase_id = Column(String(36), ForeignKey('purchase.id'), nullable=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    label = Column(String(80), nullable=False)
    email_verified = Column(Boolean, nullable=False, default=False)
    livemode = Column(Boolean, nullable=False, default=False)
    first_seen_at = Column(DateTime(timezone=True), nullable=False)
    last_seen_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True))
    __table_args__ = (Index('ix_device_user_active','user_id','revoked_at','last_seen_at'),
                      Index('uq_device_active_purchase','purchase_id',unique=True,sqlite_where=text('purchase_id IS NOT NULL AND revoked_at IS NULL'),postgresql_where=text('purchase_id IS NOT NULL AND revoked_at IS NULL')))


class Purchase(Base):
    __tablename__ = 'purchase'
    id = Column(String(36), primary_key=True)
    request_key = Column(String(36), nullable=False, unique=True)
    browser_hash = Column(String(64), nullable=False)
    stripe_session_id = Column(String(255), unique=True)
    payment_id = Column(String(255), unique=True)
    user_id = Column(String(36), ForeignKey('user_account.id'))
    status = Column(String(24), nullable=False)
    livemode = Column(Boolean, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    paid_at = Column(DateTime(timezone=True))
    activation_consumed_at = Column(DateTime(timezone=True))
    single_device = Column(Boolean, nullable=False, default=True, server_default=text('true'))
    legal_terms_version = Column(String(32))
    legal_terms_html = Column(Text)
    legal_receipt_sent_at = Column(DateTime(timezone=True))
    __table_args__ = (Index('ix_purchase_user_status','user_id','status'),)


class ComplimentaryProfile(Base):
    """Optional browser-only support reference; not a payment or analytics identity."""
    __tablename__ = 'complimentary_profile'
    id = Column(String(36), primary_key=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    granted_at = Column(DateTime(timezone=True))
    revoked_at = Column(DateTime(timezone=True))
    updated_by = Column(String(128))
    __table_args__ = (Index('ix_complimentary_profile_expiry','expires_at'),)


class SupportTicket(Base):
    __tablename__ = 'support_ticket'
    id = Column(String(36), primary_key=True)
    email = Column(String(320), nullable=False)
    reference = Column(String(36))
    details = Column(String(500), nullable=False, default='')
    livemode = Column(Boolean, nullable=False)
    status = Column(String(24), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    purchase_id = Column(String(36), ForeignKey('purchase.id'))
    legacy_device_id = Column(String(36), ForeignKey('device.id'))
    code_hash = Column(String(64), unique=True)
    expires_at = Column(DateTime(timezone=True))
    issued_by = Column(String(128))
    verified_evidence = Column(String(24))
    used_at = Column(DateTime(timezone=True))
    __table_args__ = (Index('ix_ticket_status_mode','livemode','status','created_at'),)


class MagicLink(Base):
    __tablename__ = 'magic_link'
    id = Column(String(36), primary_key=True)
    user_id = Column(String(36), ForeignKey('user_account.id'), nullable=False)
    livemode = Column(Boolean, nullable=False, default=False)
    token_hash = Column(String(64), nullable=False, unique=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True))


class PaymentEvent(Base):
    __tablename__ = 'payment_event'
    id = Column(String(255), primary_key=True)
    type = Column(String(80), nullable=False)
    processed_at = Column(DateTime(timezone=True), nullable=False)


class RefundedPayment(Base):
    __tablename__ = 'refunded_payment'
    payment_id = Column(String(255), primary_key=True)
    observed_at = Column(DateTime(timezone=True), nullable=False)


class SensitiveRate(Base):
    __tablename__ = 'sensitive_rate'
    key = Column(String(64), primary_key=True)
    count = Column(Integer, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)


class StationReport(Base):
    __tablename__ = "station_report"

    id = Column(String(36), primary_key=True)
    station_id = Column(BigInteger, ForeignKey("stations.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(12), nullable=False)
    fuel_type = Column(String(8))
    reported_price_mills = Column(Integer)
    details = Column(String(280), nullable=False)
    state = Column(String(12), nullable=False, server_default="pending")
    created_at = Column(DateTime(timezone=True), nullable=False)
    reviewed_at = Column(DateTime(timezone=True))
    reviewed_by = Column(String(128))
    proposed_latitude = Column(Float)
    proposed_longitude = Column(Float)
    original_latitude = Column(Float)
    original_longitude = Column(Float)
    original_location_source = Column(String)
    location_applied_at = Column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "(proposed_latitude IS NULL AND proposed_longitude IS NULL) OR "
            "(kind = 'location' AND proposed_latitude IS NOT NULL AND proposed_longitude IS NOT NULL "
            "AND proposed_latitude BETWEEN -90 AND 90 AND proposed_longitude BETWEEN -180 AND 180)",
            name="ck_station_report_location"
        ),
        CheckConstraint("kind IN ('price', 'rupture', 'brand', 'location')", name="ck_station_report_kind"),
        CheckConstraint("state IN ('pending', 'verified', 'dismissed')", name="ck_station_report_state"),
        CheckConstraint(
            "(kind = 'price' AND reported_price_mills BETWEEN 1 AND 9999 AND reported_price_mills IS NOT NULL) "
            "OR (kind <> 'price' AND reported_price_mills IS NULL)", name="ck_station_report_price"
        ),
        CheckConstraint(
            "(kind IN ('price', 'rupture') AND fuel_type IS NOT NULL) OR "
            "(kind IN ('brand', 'location') AND fuel_type IS NULL)", name="ck_station_report_fuel"
        ),
        Index("ix_station_report_queue", "state", "created_at", "id"),
        Index("ix_station_report_station", "station_id"),
    )


class PushDevice(Base):
    __tablename__ = "push_device"

    token_hash = Column(String(64), primary_key=True)
    endpoint = Column(String(2048), nullable=False, unique=True)
    p256dh = Column(String(88), nullable=False)
    auth = Column(String(24), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    last_attempt_at = Column(DateTime(timezone=True))


class PushThreshold(Base):
    __tablename__ = "push_threshold"

    device_hash = Column(String(64), ForeignKey("push_device.token_hash", ondelete="CASCADE"), primary_key=True)
    station_id = Column(BigInteger, ForeignKey("stations.id", ondelete="CASCADE"), primary_key=True)
    fuel_type = Column(String(8), primary_key=True)
    threshold = Column(Integer, nullable=False)
    latched = Column(Boolean, nullable=False, server_default=text("false"))
    __table_args__ = (
        CheckConstraint("threshold BETWEEN 1 AND 9999", name="ck_push_threshold_range"),
        Index("ix_push_threshold_fuel", "station_id", "fuel_type"),
    )
