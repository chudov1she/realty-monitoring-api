from __future__ import annotations

import datetime
from pathlib import Path

from sqlalchemy import Column, Float, Index, Integer, String, Text, UniqueConstraint, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from settings import get_settings


settings = get_settings()
db_file = Path(__file__).parent.parent / settings.db_path
sqlalchemy_database_url = f"sqlite:///{db_file.resolve()}"

engine = create_engine(sqlalchemy_database_url, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Listing(Base):
    __tablename__ = "listings"

    id = Column(Integer, primary_key=True, index=True)
    address = Column(String, nullable=False)
    area = Column(Float, nullable=False)
    price = Column(Float)
    url = Column(String, nullable=False, unique=True)
    description = Column(String)
    first_seen_date = Column(String, default=lambda: datetime.datetime.now().isoformat())
    city = Column(String, nullable=False, default="")
    category_id = Column(Integer, nullable=True)
    category_name = Column(String, nullable=True)
    category_color = Column(String, nullable=True)

    __table_args__ = (
        UniqueConstraint("address", "area", name="_address_area_uc"),
        Index("ix_address_area", "address", "area"),
    )


class RunHistory(Base):
    __tablename__ = "run_history"

    id = Column(Integer, primary_key=True, index=True)
    started_at = Column(String, nullable=False)
    finished_at = Column(String, nullable=True)
    status = Column(String, nullable=False, index=True)
    total_ads = Column(Integer, default=0)
    total_filtered_ads = Column(Integer, default=0)
    total_new_listings = Column(Integer, default=0)
    reports_generated = Column(Integer, default=0)
    emails_sent = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    details_json = Column(Text, nullable=True)


class AppSetting(Base):
    __tablename__ = "app_settings"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String, nullable=False, unique=True, index=True)
    value_json = Column(Text, nullable=False)
    updated_at = Column(
        String,
        nullable=False,
        default=lambda: datetime.datetime.now().isoformat(),
    )


def init_db() -> None:
    db_file.parent.mkdir(exist_ok=True)
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def is_listing_new(db: Session, address: str, area: float) -> bool:
    return db.query(Listing).filter_by(address=address, area=area).first() is None


def add_listing(db: Session, ad: dict) -> Listing:
    new_listing = Listing(
        address=ad["address"],
        area=ad["area"],
        price=ad["price"],
        url=ad["url"],
        description=ad.get("description", ""),
        city=ad.get("city", ""),
        category_id=ad.get("category_id"),
        category_name=ad.get("category_name"),
        category_color=ad.get("category_color"),
    )
    db.add(new_listing)
    db.commit()
    db.refresh(new_listing)
    return new_listing