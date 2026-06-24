"""Pydantic v2 schemas for request/response validation."""
from __future__ import annotations
from datetime import date, datetime
from typing import Optional, List
from pydantic import BaseModel, Field, model_validator


# ── Emission Factors ─────────────────────────────────────────────────────────
class EmissionFactorOut(BaseModel):
    id: int
    activity_type: str
    scope: str
    unit: str
    co2e_factor: float
    source: str
    valid_from: date
    valid_to: Optional[date]
    is_active: bool
    notes: Optional[str]
    model_config = {"from_attributes": True}


# ── Emission Records ─────────────────────────────────────────────────────────
class EmissionRecordCreate(BaseModel):
    activity_date: date
    activity_type: str = Field(..., examples=["Diesel", "Grid Electricity"])
    scope: str         = Field(..., pattern="^Scope[12]$")
    quantity: float    = Field(..., gt=0)
    unit: str
    source_location: Optional[str] = None
    notes: Optional[str] = None


class EmissionRecordOut(BaseModel):
    id: int
    factor_id: int
    activity_date: date
    activity_type: str
    scope: str
    quantity: float
    unit: str
    co2e_calculated: float
    co2e_override: Optional[float]
    is_overridden: bool
    co2e_final: float
    source_location: Optional[str]
    notes: Optional[str]
    created_at: datetime
    model_config = {"from_attributes": True}


# ── Manual Override ──────────────────────────────────────────────────────────
class OverrideRequest(BaseModel):
    new_co2e_value: float = Field(..., gt=0)
    changed_by: str
    reason: str = Field(..., min_length=10)


class OverrideOut(BaseModel):
    record_id: int
    old_value: float
    new_value: float
    changed_by: str
    reason: str
    timestamp: datetime
    model_config = {"from_attributes": True}


# ── Business Metrics ─────────────────────────────────────────────────────────
class BusinessMetricCreate(BaseModel):
    date: date
    metric_name: str
    value: float = Field(..., gt=0)
    unit: str
    notes: Optional[str] = None


class BusinessMetricOut(BaseModel):
    id: int
    date: date
    metric_name: str
    value: float
    unit: str
    model_config = {"from_attributes": True}


# ── Analytics Responses ──────────────────────────────────────────────────────
class ScopeBreakdown(BaseModel):
    scope1: float
    scope2: float
    total: float


class YoYResponse(BaseModel):
    current_year: int
    previous_year: int
    current: ScopeBreakdown
    previous: ScopeBreakdown
    yoy_change_pct: float
    monthly_current: List[dict]
    monthly_previous: List[dict]


class HotspotItem(BaseModel):
    activity_type: str
    scope: str
    total_co2e: float
    percentage: float
    record_count: int


class HotspotResponse(BaseModel):
    period: str
    total_co2e: float
    hotspots: List[HotspotItem]


class IntensityResponse(BaseModel):
    period: str
    metric_name: str
    total_co2e_kg: float
    total_metric_value: float
    metric_unit: str
    intensity: float          # kgCO2e per unit
    intensity_unit: str
    scope1_co2e: float
    scope2_co2e: float


class MonthlyTrendPoint(BaseModel):
    month: str
    scope1: float
    scope2: float
    total: float


class DashboardSummary(BaseModel):
    current_year: int
    ytd_total_co2e: float
    ytd_scope1: float
    ytd_scope2: float
    yoy_change_pct: float
    intensity_current: Optional[float]
    intensity_unit: str
    top_hotspot: str
    active_factors_count: int
    total_records: int
