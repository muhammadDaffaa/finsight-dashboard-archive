"""
CC Monitoring Data Models
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class CCTransaction(BaseModel):
    """Credit card transaction"""
    date: str
    description: str
    amount: int
    category: str
    tags: List[str] = Field(default_factory=list)
    is_cc: bool = True


class CCUtilization(BaseModel):
    """Credit card utilization metrics"""
    credit_limit: int
    pending_charges: int
    next_bill_amount: int
    utilization_percent: float
    available_credit: int
    days_to_bill: int
    last_updated: str


class CCCategoryBreakdown(BaseModel):
    """CC spending by category"""
    category: str
    amount: int
    percentage: float
    transaction_count: int


class CCSpendingTrend(BaseModel):
    """CC spending trend over time"""
    date: str
    daily_total: int
    transactions: List[CCTransaction]


class CCMonitoringAlert(BaseModel):
    """CC monitoring alert"""
    severity: str  # "critical", "high", "warning", "info"
    type: str  # "utilization", "spending", "payment", "category"
    message: str
    metric: str
    value: Any
    threshold: Any
    triggered_at: str


class CCHealthReport(BaseModel):
    """Comprehensive CC health report"""
    utilization: CCUtilization
    category_breakdown: List[CCCategoryBreakdown]
    recent_transactions: List[CCTransaction]
    spending_trend: List[CCSpendingTrend]
    active_alerts: List[CCMonitoringAlert]
    recommendations: List[str]
    generated_at: str
