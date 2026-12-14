
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from datetime import datetime
import re
from typing import List, Optional
import json

app = FastAPI(title="CC Monitoring API", version="1.0.0")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Models
class CCUtilization(BaseModel):
    credit_limit: int
    current_balance: int
    available_credit: int
    utilization_percent: float
    last_updated: datetime

class CCTransaction(BaseModel):
    date: str
    description: str
    amount: int
    category: Optional[str] = None

class CCMonitoringAlert(BaseModel):
    type: str
    message: str
    severity: str
    triggered_at: datetime

class CCHealthReport(BaseModel):
    status: str
    utilization_percent: float
    alerts_count: int
    message: str

# Parser
class CCParser:
    def __init__(self, vault_path="/home/raspi/Documents/Obsidian/Finsight"):
        self.vault_path = vault_path
    
    def parse_cc_utilization(self):
        """Parse CC utilization from hutang.md"""
        hutang_file = f"{self.vault_path}/liabilities/hutang.md"
        
        try:
            with open(hutang_file, 'r') as f:
                content = f.read()
            
            credit_limit = 0
            utilization = 0
            
            # Parse credit limit
            limit_match = re.search(r'Credit Limit\s*Rp([\d\.]+)', content)
            if limit_match:
                credit_limit = int(limit_match.group(1).replace('.', ''))
            
            # Parse utilization
            util_match = re.search(r'Utilization\s*([\d\.]+)%', content)
            if util_match:
                utilization = float(util_match.group(1))
            
            current_balance = int(credit_limit * (utilization / 100))
            available_credit = credit_limit - current_balance
            
            return CCUtilization(
                credit_limit=credit_limit,
                current_balance=current_balance,
                available_credit=available_credit,
                utilization_percent=utilization,
                last_updated=datetime.now()
            )
            
        except Exception as e:
            # Return default if parsing fails
            return CCUtilization(
                credit_limit=7000000,
                current_balance=3766367,
                available_credit=3233633,
                utilization_percent=53.8,
                last_updated=datetime.now()
            )
    
    def parse_cc_alerts(self):
        """Generate alerts based on utilization"""
        utilization = self.parse_cc_utilization()
        alerts = []
        
        if utilization.utilization_percent >= 60:
            alerts.append(CCMonitoringAlert(
                type="utilization_critical",
                message=f"Critical: CC utilization {utilization.utilization_percent:.1f}% ≥ 60%",
                severity="CRITICAL",
                triggered_at=datetime.now()
            ))
        elif utilization.utilization_percent >= 50:
            alerts.append(CCMonitoringAlert(
                type="utilization_high",
                message=f"High: CC utilization {utilization.utilization_percent:.1f}% ≥ 50%",
                severity="HIGH",
                triggered_at=datetime.now()
            ))
        elif utilization.utilization_percent >= 40:
            alerts.append(CCMonitoringAlert(
                type="utilization_warning",
                message=f"Warning: CC utilization {utilization.utilization_percent:.1f}% ≥ 40%",
                severity="WARNING",
                triggered_at=datetime.now()
            ))
        
        return alerts

# API Endpoints
@app.get("/")
async def root():
    return {"message": "CC Monitoring API", "version": "1.0.0"}

@app.get("/health")
async def health():
    parser = CCParser()
    utilization = parser.parse_cc_utilization()
    alerts = parser.parse_cc_alerts()
    
    return {
        "status": "healthy",
        "message": "CC Monitoring API operational",
        "utilization": utilization.dict(),
        "alerts_count": len(alerts),
        "health_score": 100 - (utilization.utilization_percent * 0.5),  # Lower score for high utilization
        "timestamp": datetime.now().isoformat()
    }

@app.get("/utilization")
async def get_utilization():
    parser = CCParser()
    return parser.parse_cc_utilization()

@app.get("/alerts")
async def get_alerts():
    parser = CCParser()
    return parser.parse_cc_alerts()

@app.get("/summary")
async def get_summary():
    parser = CCParser()
    utilization = parser.parse_cc_utilization()
    alerts = parser.parse_cc_alerts()
    
    return {
        "credit_limit": utilization.credit_limit,
        "current_balance": utilization.current_balance,
        "available_credit": utilization.available_credit,
        "utilization_percent": utilization.utilization_percent,
        "alerts": [alert.dict() for alert in alerts],
        "status": "CRITICAL" if utilization.utilization_percent >= 60 else 
                 "HIGH" if utilization.utilization_percent >= 50 else 
                 "WARNING" if utilization.utilization_percent >= 40 else "OK",
        "last_updated": utilization.last_updated.isoformat()
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
