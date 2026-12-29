"""Daily anonymous page-delivery aggregates, no visitor attributes."""
from sqlalchemy import BigInteger, CheckConstraint, Column, Date, String
from db import Base


class PageDelivery(Base):
    __tablename__ = "page_delivery_daily"
    day = Column(Date, primary_key=True)
    page = Column(String(16), primary_key=True)
    count = Column(BigInteger, nullable=False)
    __table_args__ = (
        CheckConstraint("page IN ('map','overview','about','city','daily_browser')", name="ck_delivery_page"),
        CheckConstraint("count >= 0", name="ck_delivery_count"),
    )
