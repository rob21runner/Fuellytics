"""Persistent single first-party sponsor campaign; no ad-network credentials."""
from db import Base
from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, Integer, LargeBinary, String
from sqlalchemy.orm import deferred


class AdCampaign(Base):
    __tablename__ = "ad_campaign"
    id = Column(Integer, primary_key=True)
    enabled = Column(Boolean, nullable=False)
    title = Column(String(100), nullable=False)
    body = Column(String(180), nullable=False)
    url = Column(String(2048), nullable=False)
    local_image = Column(String(512))
    image_key = Column(String(36))
    image_data = deferred(Column(LargeBinary))
    updated_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_ad_campaign_singleton"),
        CheckConstraint("(image_key IS NULL AND image_data IS NULL) OR (image_key IS NOT NULL AND image_data IS NOT NULL AND local_image IS NULL)", name="ck_ad_campaign_image"),
    )
