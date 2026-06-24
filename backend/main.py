"""
GHG Carbon Emissions Reporting Platform — FastAPI Backend
Implements GHG Protocol Scope 1 & 2 with advanced analytics.
"""
import os
from datetime import date, datetime
from typing import Optional, List
from collections import defaultdict

from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import func, extract, and_, or_

from .database import (
    EmissionFactor, EmissionRecord, AuditLog,
    BusinessMetric, get_db, init_db
)
from .schemas import (
    EmissionFactorOut, EmissionRecordCreate, EmissionRecordOut,
    OverrideRequest, OverrideOut, BusinessMetricCreate, BusinessMetricOut,
    YoYResponse, HotspotResponse, HotspotItem, IntensityResponse,
    MonthlyTrendPoint, DashboardSummary, ScopeBreakdown
)

# ─────────────────────────────────────────────
app = FastAPI(
    title="GHG Carbon Emissions Platform",
    description="GHG Protocol-aligned Scope 1 & 2 emissions tracking with advanced analytics.",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

# Mount static + frontend
BASE = os.path.dirname(os.path.dirname(__file__))
FRONTEND = os.path.join(BASE, "frontend")
STATIC   = os.path.join(BASE, "static")
if os.path.exists(STATIC):
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

@app.on_event("startup")
def startup():
    init_db()

@app.get("/", include_in_schema=False)
def root():
    return FileResponse(os.path.join(FRONTEND, "index.html"))

@app.get("/health")
def health():
    return {"status": "ok", "version": "1.0.0"}


# ─────────────────────────────────────────────
# HELPER: Historical Emission Factor Lookup
# ─────────────────────────────────────────────
def get_factor_for_date(db: Session, activity_type: str, activity_date: date) -> EmissionFactor:
    """
    Core historical accuracy engine:
    Returns the emission factor that was VALID on the given activity date.
    This ensures past records use historically correct factors.
    """
    factor = db.query(EmissionFactor).filter(
        EmissionFactor.activity_type == activity_type,
        EmissionFactor.valid_from <= activity_date,
        or_(
            EmissionFactor.valid_to == None,
            EmissionFactor.valid_to >= activity_date
        )
    ).order_by(EmissionFactor.valid_from.desc()).first()

    if not factor:
        raise HTTPException(
            status_code=404,
            detail=f"No emission factor found for '{activity_type}' on {activity_date}. "
                   f"Check EmissionFactors table for valid date ranges."
        )
    return factor


def co2e_final(record: EmissionRecord) -> float:
    return record.co2e_override if record.is_overridden else record.co2e_calculated


# ─────────────────────────────────────────────
# EMISSION FACTORS
# ─────────────────────────────────────────────
@app.get("/api/factors", response_model=List[EmissionFactorOut], tags=["Master Data"])
def list_factors(active_only: bool = False, db: Session = Depends(get_db)):
    """List all emission factors (optionally filter to currently active only)."""
    q = db.query(EmissionFactor)
    if active_only:
        q = q.filter(EmissionFactor.is_active == True)
    return q.order_by(EmissionFactor.activity_type, EmissionFactor.valid_from).all()


# ─────────────────────────────────────────────
# EMISSION RECORDS — Scope 1 & 2
# ─────────────────────────────────────────────
@app.post("/api/emissions", response_model=EmissionRecordOut, status_code=201, tags=["Emissions"])
def create_emission(payload: EmissionRecordCreate, db: Session = Depends(get_db)):
    """
    Create a new emission record.
    Automatically selects the emission factor valid at `activity_date` (historical accuracy).
    """
    factor = get_factor_for_date(db, payload.activity_type, payload.activity_date)

    # Validate scope matches factor
    if factor.scope != payload.scope:
        raise HTTPException(
            status_code=422,
            detail=f"Scope mismatch: '{payload.activity_type}' is classified as {factor.scope}, not {payload.scope}."
        )

    co2e = round(payload.quantity * factor.co2e_factor, 4)

    record = EmissionRecord(
        factor_id=factor.id,
        activity_date=payload.activity_date,
        activity_type=payload.activity_type,
        scope=payload.scope,
        quantity=payload.quantity,
        unit=payload.unit or factor.unit,
        co2e_calculated=co2e,
        source_location=payload.source_location,
        notes=payload.notes,
    )
    db.add(record)
    db.flush()

    # Audit log for creation
    db.add(AuditLog(
        record_id=record.id, action="CREATE",
        old_value=None, new_value=co2e,
        changed_by="system",
        reason=f"Initial creation via API — factor {factor.source} ({factor.valid_from}→{factor.valid_to or 'active'})"
    ))
    db.commit()
    db.refresh(record)

    record.co2e_final = co2e_final(record)
    return record


@app.get("/api/emissions", response_model=List[EmissionRecordOut], tags=["Emissions"])
def list_emissions(
    scope: Optional[str] = None,
    year: Optional[int]  = None,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    """List emission records with optional scope/year filters."""
    q = db.query(EmissionRecord)
    if scope: q = q.filter(EmissionRecord.scope == scope)
    if year:  q = q.filter(extract("year", EmissionRecord.activity_date) == year)
    records = q.order_by(EmissionRecord.activity_date.desc()).limit(limit).all()
    for r in records:
        r.co2e_final = co2e_final(r)
    return records


@app.get("/api/emissions/{record_id}", response_model=EmissionRecordOut, tags=["Emissions"])
def get_emission(record_id: int, db: Session = Depends(get_db)):
    r = db.query(EmissionRecord).get(record_id)
    if not r:
        raise HTTPException(404, "Record not found")
    r.co2e_final = co2e_final(r)
    return r


# ─────────────────────────────────────────────
# MANUAL OVERRIDE (with full audit trail)
# ─────────────────────────────────────────────
@app.patch("/api/emissions/{record_id}/override", response_model=OverrideOut, tags=["Emissions"])
def override_emission(record_id: int, payload: OverrideRequest, db: Session = Depends(get_db)):
    """
    Override a calculated emission value with a manual value.
    Records full audit trail in AuditLog (who changed it, when, why, old/new values).
    """
    record = db.query(EmissionRecord).get(record_id)
    if not record:
        raise HTTPException(404, "Emission record not found")

    old_value = record.co2e_override if record.is_overridden else record.co2e_calculated

    record.co2e_override = payload.new_co2e_value
    record.is_overridden = True
    record.updated_at    = datetime.utcnow()

    audit = AuditLog(
        record_id=record.id,
        action="OVERRIDE",
        old_value=old_value,
        new_value=payload.new_co2e_value,
        changed_by=payload.changed_by,
        reason=payload.reason,
        timestamp=datetime.utcnow()
    )
    db.add(audit)
    db.commit()

    return OverrideOut(
        record_id=record.id,
        old_value=old_value,
        new_value=payload.new_co2e_value,
        changed_by=payload.changed_by,
        reason=payload.reason,
        timestamp=audit.timestamp
    )


@app.delete("/api/emissions/{record_id}/override", tags=["Emissions"])
def revert_override(record_id: int, changed_by: str, reason: str, db: Session = Depends(get_db)):
    """Revert a manual override, restoring the calculated value."""
    record = db.query(EmissionRecord).get(record_id)
    if not record or not record.is_overridden:
        raise HTTPException(404, "No active override found for this record")

    old_override = record.co2e_override
    record.co2e_override = None
    record.is_overridden = False
    record.updated_at    = datetime.utcnow()

    db.add(AuditLog(
        record_id=record.id, action="REVERT",
        old_value=old_override, new_value=record.co2e_calculated,
        changed_by=changed_by, reason=reason
    ))
    db.commit()
    return {"message": "Override reverted", "restored_value": record.co2e_calculated}


@app.get("/api/audit-log", tags=["Audit"])
def get_audit_log(record_id: Optional[int] = None, limit: int = 50, db: Session = Depends(get_db)):
    """Retrieve the full audit trail."""
    q = db.query(AuditLog)
    if record_id:
        q = q.filter(AuditLog.record_id == record_id)
    logs = q.order_by(AuditLog.timestamp.desc()).limit(limit).all()
    return [
        {
            "id": l.id, "record_id": l.record_id, "action": l.action,
            "old_value": l.old_value, "new_value": l.new_value,
            "changed_by": l.changed_by, "reason": l.reason,
            "timestamp": l.timestamp.isoformat()
        }
        for l in logs
    ]


# ─────────────────────────────────────────────
# BUSINESS METRICS
# ─────────────────────────────────────────────
@app.post("/api/business-metrics", response_model=BusinessMetricOut, status_code=201, tags=["Business Metrics"])
def add_metric(payload: BusinessMetricCreate, db: Session = Depends(get_db)):
    m = BusinessMetric(**payload.model_dump())
    db.add(m); db.commit(); db.refresh(m)
    return m


@app.get("/api/business-metrics", response_model=List[BusinessMetricOut], tags=["Business Metrics"])
def list_metrics(metric_name: Optional[str] = None, year: Optional[int] = None, db: Session = Depends(get_db)):
    q = db.query(BusinessMetric)
    if metric_name: q = q.filter(BusinessMetric.metric_name == metric_name)
    if year: q = q.filter(extract("year", BusinessMetric.date) == year)
    return q.order_by(BusinessMetric.date.desc()).all()


# ─────────────────────────────────────────────
# ANALYTICS: Year-over-Year (YoY)
# ─────────────────────────────────────────────
@app.get("/api/analytics/yoy", response_model=YoYResponse, tags=["Analytics"])
def yoy_emissions(
    year: Optional[int] = None,
    db: Session = Depends(get_db)
):
    """
    Year-over-Year emissions comparison by Scope.
    Returns Scope 1, Scope 2, and monthly breakdowns for current vs previous year.
    """
    current_year = year or datetime.utcnow().year

    def get_scope_totals(yr):
        rows = db.query(
            EmissionRecord.scope,
            func.sum(func.coalesce(EmissionRecord.co2e_override, EmissionRecord.co2e_calculated))
        ).filter(
            extract("year", EmissionRecord.activity_date) == yr
        ).group_by(EmissionRecord.scope).all()
        result = {"Scope1": 0.0, "Scope2": 0.0}
        for scope, total in rows:
            result[scope] = round(total or 0, 2)
        return result

    def get_monthly(yr):
        rows = db.query(
            extract("month", EmissionRecord.activity_date).label("month"),
            EmissionRecord.scope,
            func.sum(func.coalesce(EmissionRecord.co2e_override, EmissionRecord.co2e_calculated))
        ).filter(
            extract("year", EmissionRecord.activity_date) == yr
        ).group_by("month", EmissionRecord.scope).all()

        monthly = defaultdict(lambda: {"Scope1": 0.0, "Scope2": 0.0})
        for month, scope, total in rows:
            monthly[int(month)][scope] = round(total or 0, 2)

        return [
            {"month": m, "scope1": monthly[m]["Scope1"], "scope2": monthly[m]["Scope2"],
             "total": round(monthly[m]["Scope1"] + monthly[m]["Scope2"], 2)}
            for m in range(1, 13)
        ]

    curr = get_scope_totals(current_year)
    prev = get_scope_totals(current_year - 1)

    curr_total = curr["Scope1"] + curr["Scope2"]
    prev_total = prev["Scope1"] + prev["Scope2"]
    yoy_pct    = round((curr_total - prev_total) / prev_total * 100, 2) if prev_total else 0

    return YoYResponse(
        current_year=current_year,
        previous_year=current_year - 1,
        current=ScopeBreakdown(scope1=curr["Scope1"], scope2=curr["Scope2"], total=round(curr_total, 2)),
        previous=ScopeBreakdown(scope1=prev["Scope1"], scope2=prev["Scope2"], total=round(prev_total, 2)),
        yoy_change_pct=yoy_pct,
        monthly_current=get_monthly(current_year),
        monthly_previous=get_monthly(current_year - 1),
    )


# ─────────────────────────────────────────────
# ANALYTICS: Emission Hotspot
# ─────────────────────────────────────────────
@app.get("/api/analytics/hotspot", response_model=HotspotResponse, tags=["Analytics"])
def emission_hotspot(year: Optional[int] = None, db: Session = Depends(get_db)):
    """
    Breaks down total emissions by activity source (Diesel, Grid Electricity, etc.).
    Identifies the largest emission contributors.
    """
    yr = year or datetime.utcnow().year
    rows = db.query(
        EmissionRecord.activity_type,
        EmissionRecord.scope,
        func.sum(func.coalesce(EmissionRecord.co2e_override, EmissionRecord.co2e_calculated)).label("total"),
        func.count(EmissionRecord.id).label("count")
    ).filter(
        extract("year", EmissionRecord.activity_date) == yr
    ).group_by(EmissionRecord.activity_type, EmissionRecord.scope)\
     .order_by(func.sum(func.coalesce(EmissionRecord.co2e_override, EmissionRecord.co2e_calculated)).desc())\
     .all()

    grand_total = sum(r.total or 0 for r in rows)

    hotspots = [
        HotspotItem(
            activity_type=r.activity_type, scope=r.scope,
            total_co2e=round(r.total or 0, 2),
            percentage=round((r.total or 0) / grand_total * 100, 2) if grand_total else 0,
            record_count=r.count
        )
        for r in rows
    ]

    return HotspotResponse(
        period=str(yr),
        total_co2e=round(grand_total, 2),
        hotspots=hotspots
    )


# ─────────────────────────────────────────────
# ANALYTICS: Emission Intensity
# ─────────────────────────────────────────────
@app.get("/api/analytics/intensity", response_model=IntensityResponse, tags=["Analytics"])
def emission_intensity(
    year: Optional[int] = None,
    metric_name: str = "Tonnes of Steel Produced",
    db: Session = Depends(get_db)
):
    """
    Calculates kgCO2e per unit of production for a given year.
    e.g. kgCO2e per Tonne of Steel Produced.
    """
    yr = year or datetime.utcnow().year

    # Total CO2e for the year
    result = db.query(
        EmissionRecord.scope,
        func.sum(func.coalesce(EmissionRecord.co2e_override, EmissionRecord.co2e_calculated))
    ).filter(
        extract("year", EmissionRecord.activity_date) == yr
    ).group_by(EmissionRecord.scope).all()

    scope_map = {r[0]: r[1] or 0 for r in result}
    scope1 = scope_map.get("Scope1", 0)
    scope2 = scope_map.get("Scope2", 0)
    total_co2e = scope1 + scope2

    # Total metric for the year
    metric_total = db.query(func.sum(BusinessMetric.value)).filter(
        BusinessMetric.metric_name == metric_name,
        extract("year", BusinessMetric.date) == yr
    ).scalar() or 0

    metric_unit = db.query(BusinessMetric.unit).filter(
        BusinessMetric.metric_name == metric_name
    ).first()
    unit_str = metric_unit[0] if metric_unit else "unit"

    intensity = round(total_co2e / metric_total, 4) if metric_total else 0

    return IntensityResponse(
        period=str(yr),
        metric_name=metric_name,
        total_co2e_kg=round(total_co2e, 2),
        total_metric_value=round(metric_total, 2),
        metric_unit=unit_str,
        intensity=intensity,
        intensity_unit=f"kgCO₂e / {unit_str}",
        scope1_co2e=round(scope1, 2),
        scope2_co2e=round(scope2, 2),
    )


# ─────────────────────────────────────────────
# ANALYTICS: Monthly Trend
# ─────────────────────────────────────────────
@app.get("/api/analytics/monthly-trend", tags=["Analytics"])
def monthly_trend(year: Optional[int] = None, db: Session = Depends(get_db)):
    """Monthly emission totals by Scope for the given year — for trend line chart."""
    yr = year or datetime.utcnow().year

    rows = db.query(
        extract("month", EmissionRecord.activity_date).label("month"),
        EmissionRecord.scope,
        func.sum(func.coalesce(EmissionRecord.co2e_override, EmissionRecord.co2e_calculated))
    ).filter(
        extract("year", EmissionRecord.activity_date) == yr
    ).group_by("month", EmissionRecord.scope).all()

    MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    monthly = defaultdict(lambda: {"Scope1": 0.0, "Scope2": 0.0})
    for month, scope, total in rows:
        monthly[int(month)][scope] = round(total or 0, 2)

    return [
        {
            "month": MONTHS[m-1], "month_num": m,
            "scope1": monthly[m]["Scope1"],
            "scope2": monthly[m]["Scope2"],
            "total": round(monthly[m]["Scope1"] + monthly[m]["Scope2"], 2)
        }
        for m in range(1, 13)
    ]


# ─────────────────────────────────────────────
# DASHBOARD SUMMARY (single endpoint for KPI cards)
# ─────────────────────────────────────────────
@app.get("/api/analytics/dashboard", response_model=DashboardSummary, tags=["Analytics"])
def dashboard_summary(year: Optional[int] = None, db: Session = Depends(get_db)):
    """Single endpoint for all KPI cards on the dashboard."""
    yr = year or datetime.utcnow().year

    # YTD emissions
    rows = db.query(
        EmissionRecord.scope,
        func.sum(func.coalesce(EmissionRecord.co2e_override, EmissionRecord.co2e_calculated))
    ).filter(
        extract("year", EmissionRecord.activity_date) == yr
    ).group_by(EmissionRecord.scope).all()

    scope_map = {r[0]: r[1] or 0 for r in rows}
    s1 = scope_map.get("Scope1", 0)
    s2 = scope_map.get("Scope2", 0)
    total = s1 + s2

    # Previous year total
    prev_rows = db.query(
        func.sum(func.coalesce(EmissionRecord.co2e_override, EmissionRecord.co2e_calculated))
    ).filter(extract("year", EmissionRecord.activity_date) == yr - 1).scalar() or 0

    yoy = round((total - prev_rows) / prev_rows * 100, 2) if prev_rows else 0

    # Intensity
    metric_total = db.query(func.sum(BusinessMetric.value)).filter(
        BusinessMetric.metric_name == "Tonnes of Steel Produced",
        extract("year", BusinessMetric.date) == yr
    ).scalar() or 0
    intensity = round(total / metric_total, 2) if metric_total else None

    # Top hotspot
    top = db.query(
        EmissionRecord.activity_type,
        func.sum(func.coalesce(EmissionRecord.co2e_override, EmissionRecord.co2e_calculated)).label("t")
    ).filter(
        extract("year", EmissionRecord.activity_date) == yr
    ).group_by(EmissionRecord.activity_type).order_by(func.sum(
        func.coalesce(EmissionRecord.co2e_override, EmissionRecord.co2e_calculated)
    ).desc()).first()

    active_factors = db.query(EmissionFactor).filter(EmissionFactor.is_active == True).count()
    total_records  = db.query(EmissionRecord).count()

    return DashboardSummary(
        current_year=yr,
        ytd_total_co2e=round(total, 2),
        ytd_scope1=round(s1, 2),
        ytd_scope2=round(s2, 2),
        yoy_change_pct=yoy,
        intensity_current=intensity,
        intensity_unit="kgCO₂e / Tonne Steel",
        top_hotspot=top[0] if top else "N/A",
        active_factors_count=active_factors,
        total_records=total_records,
    )
