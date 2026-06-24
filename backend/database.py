"""
GHG Platform — Database Models & Seed Data
SQLAlchemy ORM with SQLite (swap to Postgres in production via DATABASE_URL)
"""
import os
from datetime import date, datetime
from sqlalchemy import (
    Column, Integer, String, Float, Date, DateTime,
    Boolean, ForeignKey, Text, create_engine, event
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ghg_platform.db")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

# Enable WAL mode for SQLite concurrency
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_conn, _):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


# ─── TABLES ─────────────────────────────────────────────────────────────────

class EmissionFactor(Base):
    """
    Versioned emission factors per activity type.
    Historical accuracy: use factor valid at the time of activity.
    """
    __tablename__ = "emission_factors"

    id           = Column(Integer, primary_key=True, index=True)
    activity_type= Column(String(100), nullable=False, index=True)  # e.g. "Diesel"
    scope        = Column(String(10),  nullable=False)               # Scope1 | Scope2
    unit         = Column(String(30),  nullable=False)               # Litres, kWh, m3
    co2e_factor  = Column(Float,       nullable=False)               # kgCO2e per unit
    source       = Column(String(100), nullable=False)               # IPCC 2021, DEFRA 2023
    valid_from   = Column(Date,        nullable=False)
    valid_to     = Column(Date,        nullable=True)                # NULL = currently active
    is_active    = Column(Boolean,     default=True)
    notes        = Column(Text,        nullable=True)
    created_at   = Column(DateTime,    default=datetime.utcnow)

    records      = relationship("EmissionRecord", back_populates="factor")


class EmissionRecord(Base):
    """
    Each individual emission entry — links to the factor valid at that time.
    """
    __tablename__ = "emission_records"

    id              = Column(Integer, primary_key=True, index=True)
    factor_id       = Column(Integer, ForeignKey("emission_factors.id"), nullable=False)
    organization    = Column(String(100), default="APU Corp")
    activity_date   = Column(Date,    nullable=False, index=True)
    activity_type   = Column(String(100), nullable=False)
    scope           = Column(String(10),  nullable=False)
    quantity        = Column(Float,   nullable=False)          # activity data (Litres, kWh…)
    unit            = Column(String(30),  nullable=False)
    co2e_calculated = Column(Float,   nullable=False)          # = quantity × factor
    co2e_override   = Column(Float,   nullable=True)           # set if manually overridden
    is_overridden   = Column(Boolean, default=False)
    source_location = Column(String(100), nullable=True)       # e.g. "Plant A"
    notes           = Column(Text,    nullable=True)
    created_at      = Column(DateTime, default=datetime.utcnow)
    updated_at      = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    factor  = relationship("EmissionFactor", back_populates="records")
    audits  = relationship("AuditLog", back_populates="record")

    @property
    def co2e_final(self):
        return self.co2e_override if self.is_overridden else self.co2e_calculated


class AuditLog(Base):
    """
    Full audit trail for every manual override.
    """
    __tablename__ = "audit_log"

    id              = Column(Integer, primary_key=True, index=True)
    record_id       = Column(Integer, ForeignKey("emission_records.id"), nullable=False)
    action          = Column(String(50),  nullable=False)     # OVERRIDE | REVERT | CREATE
    old_value       = Column(Float,   nullable=True)
    new_value       = Column(Float,   nullable=True)
    changed_by      = Column(String(100), nullable=False)
    reason          = Column(Text,    nullable=False)
    timestamp       = Column(DateTime, default=datetime.utcnow)

    record = relationship("EmissionRecord", back_populates="audits")


class BusinessMetric(Base):
    """
    Key business metrics for emission intensity calculations.
    e.g. Tonnes of Steel Produced, Number of Employees, Revenue (USD)
    """
    __tablename__ = "business_metrics"

    id          = Column(Integer, primary_key=True, index=True)
    date        = Column(Date,    nullable=False, index=True)
    metric_name = Column(String(100), nullable=False)   # "Tonnes of Steel Produced"
    value       = Column(Float,   nullable=False)
    unit        = Column(String(50), nullable=False)    # "Tonnes", "Employees", "USD"
    notes       = Column(Text,    nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow)


# ─── SEED DATA ───────────────────────────────────────────────────────────────

def seed_database(db):
    if db.query(EmissionFactor).count() > 0:
        return  # already seeded

    # ── Emission Factors (versioned with expired past factors) ────────────────
    factors = [
        # DIESEL — Scope 1
        EmissionFactor(activity_type="Diesel", scope="Scope1", unit="Litres",
                       co2e_factor=2.68, source="DEFRA 2020",
                       valid_from=date(2020,1,1), valid_to=date(2021,12,31), is_active=False,
                       notes="Retired; replaced by DEFRA 2022 revision"),
        EmissionFactor(activity_type="Diesel", scope="Scope1", unit="Litres",
                       co2e_factor=2.71, source="DEFRA 2022",
                       valid_from=date(2022,1,1), valid_to=date(2023,12,31), is_active=False,
                       notes="Retired; updated combustion coefficients"),
        EmissionFactor(activity_type="Diesel", scope="Scope1", unit="Litres",
                       co2e_factor=2.74, source="DEFRA 2024",
                       valid_from=date(2024,1,1), valid_to=None, is_active=True,
                       notes="Currently active factor"),

        # NATURAL GAS — Scope 1
        EmissionFactor(activity_type="Natural Gas", scope="Scope1", unit="m3",
                       co2e_factor=1.89, source="IPCC AR5",
                       valid_from=date(2020,1,1), valid_to=date(2022,12,31), is_active=False),
        EmissionFactor(activity_type="Natural Gas", scope="Scope1", unit="m3",
                       co2e_factor=1.94, source="IPCC AR6 2023",
                       valid_from=date(2023,1,1), valid_to=None, is_active=True,
                       notes="Updated GWP100 from AR6"),

        # PETROL (Gasoline) — Scope 1
        EmissionFactor(activity_type="Petrol", scope="Scope1", unit="Litres",
                       co2e_factor=2.31, source="DEFRA 2022",
                       valid_from=date(2022,1,1), valid_to=date(2023,12,31), is_active=False),
        EmissionFactor(activity_type="Petrol", scope="Scope1", unit="Litres",
                       co2e_factor=2.35, source="DEFRA 2024",
                       valid_from=date(2024,1,1), valid_to=None, is_active=True),

        # GRID ELECTRICITY — Scope 2 (location-based)
        EmissionFactor(activity_type="Grid Electricity", scope="Scope2", unit="kWh",
                       co2e_factor=0.233, source="IEA Grid Mix 2020",
                       valid_from=date(2020,1,1), valid_to=date(2021,12,31), is_active=False,
                       notes="Grid emission factor decreasing as renewables increase"),
        EmissionFactor(activity_type="Grid Electricity", scope="Scope2", unit="kWh",
                       co2e_factor=0.212, source="IEA Grid Mix 2022",
                       valid_from=date(2022,1,1), valid_to=date(2023,12,31), is_active=False),
        EmissionFactor(activity_type="Grid Electricity", scope="Scope2", unit="kWh",
                       co2e_factor=0.195, source="IEA Grid Mix 2024",
                       valid_from=date(2024,1,1), valid_to=None, is_active=True,
                       notes="Reflects 2024 renewable energy expansion"),

        # DISTRICT HEATING — Scope 2
        EmissionFactor(activity_type="District Heating", scope="Scope2", unit="kWh",
                       co2e_factor=0.144, source="DEFRA 2024",
                       valid_from=date(2024,1,1), valid_to=None, is_active=True),

        # COAL — Scope 1
        EmissionFactor(activity_type="Coal", scope="Scope1", unit="kg",
                       co2e_factor=2.42, source="IPCC AR6",
                       valid_from=date(2023,1,1), valid_to=None, is_active=True),

        # LPIG — Scope 1
        EmissionFactor(activity_type="LPG", scope="Scope1", unit="Litres",
                       co2e_factor=1.56, source="DEFRA 2024",
                       valid_from=date(2024,1,1), valid_to=None, is_active=True),
    ]
    db.add_all(factors)
    db.flush()

    # ── Business Metrics (2022–2024) ──────────────────────────────────────────
    metrics = []
    import random; random.seed(42)
    for year in [2022, 2023, 2024]:
        for month in range(1, 13):
            # Monthly production data
            base_prod = 4000 + (year - 2022) * 300
            metrics.append(BusinessMetric(
                date=date(year, month, 28),
                metric_name="Tonnes of Steel Produced",
                value=round(base_prod + random.uniform(-300, 300), 1),
                unit="Tonnes"
            ))
            # Employees (stable)
            metrics.append(BusinessMetric(
                date=date(year, month, 28),
                metric_name="Number of Employees",
                value=round(820 + (year - 2022) * 40 + random.uniform(-10, 10)),
                unit="Employees"
            ))
    db.add_all(metrics)
    db.flush()

    # ── Emission Records (2022–2024 monthly) ─────────────────────────────────
    def get_factor_id(activity, act_date):
        f = db.query(EmissionFactor).filter(
            EmissionFactor.activity_type == activity,
            EmissionFactor.valid_from <= act_date,
            (EmissionFactor.valid_to == None) | (EmissionFactor.valid_to >= act_date)
        ).first()
        return f.id if f else None

    records = []
    for year in [2022, 2023, 2024]:
        for month in range(1, 13):
            act_date = date(year, month, 15)

            # Diesel (Scope 1) — factory fleet
            diesel_qty = round(8500 + (year-2022)*200 + random.uniform(-500,500), 1)
            fid = get_factor_id("Diesel", act_date)
            if fid:
                f = db.query(EmissionFactor).get(fid)
                records.append(EmissionRecord(
                    factor_id=fid, activity_date=act_date, activity_type="Diesel",
                    scope="Scope1", quantity=diesel_qty, unit="Litres",
                    co2e_calculated=round(diesel_qty * f.co2e_factor, 2),
                    source_location="Fleet Operations"
                ))

            # Natural Gas (Scope 1) — heating
            gas_qty = round(3200 + random.uniform(-200, 200) + (12-month)*80, 1)
            fid = get_factor_id("Natural Gas", act_date)
            if fid:
                f = db.query(EmissionFactor).get(fid)
                records.append(EmissionRecord(
                    factor_id=fid, activity_date=act_date, activity_type="Natural Gas",
                    scope="Scope1", quantity=gas_qty, unit="m3",
                    co2e_calculated=round(gas_qty * f.co2e_factor, 2),
                    source_location="Main Plant"
                ))

            # Grid Electricity (Scope 2)
            elec_qty = round(45000 + random.uniform(-2000,2000) + (month-6)**2 * 100, 1)
            fid = get_factor_id("Grid Electricity", act_date)
            if fid:
                f = db.query(EmissionFactor).get(fid)
                records.append(EmissionRecord(
                    factor_id=fid, activity_date=act_date, activity_type="Grid Electricity",
                    scope="Scope2", quantity=elec_qty, unit="kWh",
                    co2e_calculated=round(elec_qty * f.co2e_factor, 2),
                    source_location="All Facilities"
                ))

            # LPG (Scope 1) — from 2024
            if year >= 2024:
                fid = get_factor_id("LPG", act_date)
                if fid:
                    f = db.query(EmissionFactor).get(fid)
                    lpg_qty = round(1200 + random.uniform(-100, 100), 1)
                    records.append(EmissionRecord(
                        factor_id=fid, activity_date=act_date, activity_type="LPG",
                        scope="Scope1", quantity=lpg_qty, unit="Litres",
                        co2e_calculated=round(lpg_qty * f.co2e_factor, 2),
                        source_location="Warehouse"
                    ))

    db.add_all(records)
    db.commit()
    print(f"✅ Database seeded: {len(factors)} factors | {len(metrics)} metrics | {len(records)} emission records")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
