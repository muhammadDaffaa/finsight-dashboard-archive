"""
CC Monitoring API Routes
Provides real-time credit card monitoring endpoints
"""
from fastapi import APIRouter, HTTPException
from pathlib import Path
from datetime import datetime, timedelta
import re

# ========== MODELS ==========
class CCUtilization:
    def __init__(self, credit_limit, pending_charges, next_bill_amount, 
                 utilization_percent, available_credit, days_to_bill, last_updated):
        self.credit_limit = credit_limit
        self.pending_charges = pending_charges
        self.next_bill_amount = next_bill_amount
        self.utilization_percent = utilization_percent
        self.available_credit = available_credit
        self.days_to_bill = days_to_bill
        self.last_updated = last_updated
    
    def to_dict(self):
        return {
            "credit_limit": self.credit_limit,
            "pending_charges": self.pending_charges,
            "next_bill_amount": self.next_bill_amount,
            "utilization_percent": self.utilization_percent,
            "available_credit": self.available_credit,
            "days_to_bill": self.days_to_bill,
            "last_updated": self.last_updated
        }

# ========== PARSER ==========
class CCParser:
    def __init__(self, vault_path: str = None):
        if vault_path:
            self.vault_path = Path(vault_path)
        else:
            self.vault_path = Path("/home/raspi/Documents/Obsidian/Finsight")
        
        self.hutang_file = self.vault_path / "liabilities" / "hutang.md"
        self.transactions_dir = self.vault_path / "transactions"
    
    def get_vault_path(self) -> Path:
        return self.vault_path
    
    def parse_cc_utilization(self) -> CCUtilization:
        """Parse CC utilization from hutang.md - WORKING VERSION"""
        if not self.hutang_file.exists():
            raise FileNotFoundError(f"Hutang file not found: {self.hutang_file}")
        
        with open(self.hutang_file, 'r') as f:
            content = f.read()
        
        cc_data = {}
        lines = content.split('\n')
        
        for line in lines:
            # Parse Credit Limit
            if "Credit Limit" in line:
                matches = re.findall(r'Rp([\d\.]+)', line)
                if matches:
                    clean = matches[0].replace('.', '')
                    cc_data['credit_limit'] = int(clean)
            
            # Parse Pending Charges
            elif "Pending Charges" in line:
                matches = re.findall(r'Rp([\d\.]+)', line)
                if matches:
                    clean = matches[0].replace('.', '')
                    cc_data['pending_charges'] = int(clean)
            
            # Parse Next Bill
            elif "Next Bill" in line:
                matches = re.findall(r'~?Rp([\d\.]+)', line)
                if matches:
                    clean = matches[0].replace('.', '')
                    cc_data['next_bill_amount'] = int(clean)
            
            # Parse Utilization
            elif "Utilization" in line:
                matches = re.findall(r'([\d\.]+)%', line)
                if matches:
                    cc_data['utilization_percent'] = float(matches[0])
            
            # Parse Available Credit
            elif "Available Credit" in line:
                matches = re.findall(r'Rp([\d\.]+)', line)
                if matches:
                    clean = matches[0].replace('.', '')
                    cc_data['available_credit'] = int(clean)
        
        # Calculate days to next bill (Nov 25, 2026)
        next_bill_date = datetime(2026, 11, 25)
        days_to_bill = (next_bill_date - datetime.now()).days
        
        return CCUtilization(
            credit_limit=cc_data.get('credit_limit', 7000000),
            pending_charges=cc_data.get('pending_charges', 0),
            next_bill_amount=cc_data.get('next_bill_amount', 0),
            utilization_percent=cc_data.get('utilization_percent', 0),
            available_credit=cc_data.get('available_credit', 0),
            days_to_bill=days_to_bill,
            last_updated=datetime.now().isoformat()
        )
    
    def parse_cc_transactions(self, days: int = 7) -> list:
        """Parse CC transactions from transaction files"""
        transactions = []
        
        for i in range(days):
            date = datetime.now() - timedelta(days=i)
            date_str = date.strftime("%Y-%m-%d")
            tx_file = self.transactions_dir / f"{date_str}.md"
            
            if not tx_file.exists():
                continue
            
            try:
                with open(tx_file, 'r') as f:
                    content = f.read()
                
                for line in content.split('\n'):
                    if '|' in line and 'Rp' in line:
                        parts = [p.strip() for p in line.split('|')]
                        if len(parts) >= 8:
                            tags = parts[7] if len(parts) > 7 else ""
                            if 'cc' in tags.lower() or 'CC' in line:
                                amount_str = parts[3].replace('Rp', '').replace('.', '').strip()
                                try:
                                    amount = int(amount_str)
                                    transactions.append({
                                        "date": date_str,
                                        "description": parts[2],
                                        "amount": amount,
                                        "category": parts[5] if len(parts) > 5 else "Unknown",
                                        "tags": [tag.strip() for tag in tags.split(',') if tag.strip()],
                                        "is_cc": True
                                    })
                                except ValueError:
                                    continue
            except Exception as e:
                print(f"Error reading {tx_file}: {e}")
                continue
        
        return transactions

# ========== ROUTER ==========
cc_router = APIRouter(prefix="/api/cc", tags=["credit-card-monitoring"])

def get_parser():
    return CCParser()

# ========== API ENDPOINTS ==========
@cc_router.get("/health")
async def get_cc_health():
    """Get overall CC health status"""
    parser = get_parser()
    try:
        utilization = parser.parse_cc_utilization()
        
        # Get recent transactions
        transactions = parser.parse_cc_transactions(days=3)
        
        # Calculate some metrics
        recent_total = sum(tx["amount"] for tx in transactions)
        avg_daily = recent_total / 3 if transactions else 0
        
        return {
            "status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "vault_path": str(parser.get_vault_path()),
            "utilization": utilization.to_dict(),
            "recent_activity": {
                "transactions_count": len(transactions),
                "recent_total": recent_total,
                "average_daily": avg_daily,
                "last_transaction_date": transactions[0]["date"] if transactions else None
            },
            "message": f"CC monitoring active. Utilization: {utilization.utilization_percent:.1f}%"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting CC health: {str(e)}")

@cc_router.get("/utilization")
async def get_cc_utilization():
    """Get current CC utilization data"""
    parser = get_parser()
    try:
        utilization = parser.parse_cc_utilization()
        return utilization.to_dict()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting CC utilization: {str(e)}")

@cc_router.get("/transactions")
async def get_cc_transactions(days: int = 7):
    """Get CC transactions for specified number of days"""
    parser = get_parser()
    try:
        transactions = parser.parse_cc_transactions(days=days)
        return {
            "transactions": transactions,
            "count": len(transactions),
            "total_amount": sum(tx["amount"] for tx in transactions),
            "average_daily": sum(tx["amount"] for tx in transactions) / days if days > 0 else 0,
            "date_range": f"Last {days} days"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting CC transactions: {str(e)}")

@cc_router.get("/alerts")
async def get_cc_alerts():
    """Get CC monitoring alerts"""
    parser = get_parser()
    try:
        utilization = parser.parse_cc_utilization()
        
        alerts = []
        
        # Check utilization thresholds
        if utilization.utilization_percent >= 60:
            alerts.append({
                "severity": "critical",
                "type": "utilization",
                "message": f"Critical: Utilization ≥ 60% ({utilization.utilization_percent:.1f}%)",
                "metric": "utilization_percent",
                "value": utilization.utilization_percent,
                "threshold": 60,
                "triggered_at": datetime.now().isoformat()
            })
        elif utilization.utilization_percent >= 50:
            alerts.append({
                "severity": "high",
                "type": "utilization",
                "message": f"High: Utilization ≥ 50% ({utilization.utilization_percent:.1f}%)",
                "metric": "utilization_percent",
                "value": utilization.utilization_percent,
                "threshold": 50,
                "triggered_at": datetime.now().isoformat()
            })
        elif utilization.utilization_percent >= 40:
            alerts.append({
                "severity": "warning",
                "type": "utilization",
                "message": f"Warning: Utilization ≥ 40% ({utilization.utilization_percent:.1f}%)",
                "metric": "utilization_percent",
                "value": utilization.utilization_percent,
                "threshold": 40,
                "triggered_at": datetime.now().isoformat()
            })
        
        # Check days to bill
        if utilization.days_to_bill <= 7:
            alerts.append({
                "severity": "high",
                "type": "payment",
                "message": f"Payment due in {utilization.days_to_bill} days",
                "metric": "days_to_bill",
                "value": utilization.days_to_bill,
                "threshold": 7,
                "triggered_at": datetime.now().isoformat()
            })
        
        # Check available credit
        available_percent = (utilization.available_credit / utilization.credit_limit) * 100
        if available_percent < 30:
            alerts.append({
                "severity": "warning",
                "type": "available_credit",
                "message": f"Available credit low: {available_percent:.1f}%",
                "metric": "available_percent",
                "value": available_percent,
                "threshold": 30,
                "triggered_at": datetime.now().isoformat()
            })
        
        return {
            "alerts": alerts,
            "count": len(alerts),
            "critical": len([a for a in alerts if a["severity"] == "critical"]),
            "high": len([a for a in alerts if a["severity"] == "high"]),
            "warning": len([a for a in alerts if a["severity"] == "warning"]),
            "info": len([a for a in alerts if a["severity"] == "info"])
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting CC alerts: {str(e)}")

@cc_router.get("/breakdown")
async def get_cc_breakdown(days: int = 30):
    """Get CC spending breakdown by category"""
    parser = get_parser()
    try:
        transactions = parser.parse_cc_transactions(days=days)
        
        # Group by category
        categories = {}
        for tx in transactions:
            category = tx["category"]
            if category not in categories:
                categories[category] = {
                    "amount": 0,
                    "count": 0,
                    "transactions": []
                }
            categories[category]["amount"] += tx["amount"]
            categories[category]["count"] += 1
            categories[category]["transactions"].append(tx)
        
        total_amount = sum(cat["amount"] for cat in categories.values())
        
        # Convert to response format
        breakdown = []
        for category, data in categories.items():
            percentage = (data["amount"] / total_amount * 100) if total_amount > 0 else 0
            breakdown.append({
                "category": category,
                "amount": data["amount"],
                "percentage": percentage,
                "transaction_count": data["count"],
                "average_per_transaction": data["amount"] / data["count"] if data["count"] > 0 else 0
            })
        
        # Sort by amount descending
        breakdown.sort(key=lambda x: x["amount"], reverse=True)
        
        return breakdown
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting CC breakdown: {str(e)}")

@cc_router.get("/summary")
async def get_cc_summary():
    """Get comprehensive CC summary"""
    parser = get_parser()
    try:
        utilization = parser.parse_cc_utilization()
        transactions = parser.parse_cc_transactions(days=30)
        
        # Get alerts data
        alerts = []
        if utilization.utilization_percent >= 50:
            alerts.append({"severity": "high", "message": f"Utilization high: {utilization.utilization_percent:.1f}%"})
        if utilization.days_to_bill <= 14:
            alerts.append({"severity": "warning", "message": f"Payment due in {utilization.days_to_bill} days"})
        
        # Get breakdown
        categories = {}
        for tx in transactions:
            category = tx["category"]
            categories[category] = categories.get(category, 0) + tx["amount"]
        
        total_amount = sum(categories.values())
        top_categories = []
        for category, amount in sorted(categories.items(), key=lambda x: x[1], reverse=True)[:3]:
            percentage = (amount / total_amount * 100) if total_amount > 0 else 0
            top_categories.append({
                "category": category,
                "amount": amount,
                "percentage": percentage
            })
        
        # Calculate monthly spending
        monthly_total = sum(tx["amount"] for tx in transactions)
        
        return {
            "utilization": utilization.to_dict(),
            "monthly_spending": {
                "total": monthly_total,
                "average_daily": monthly_total / 30,
                "transaction_count": len(transactions)
            },
            "alerts": {
                "count": len(alerts),
                "critical": len([a for a in alerts if a["severity"] == "critical"]),
                "high": len([a for a in alerts if a["severity"] == "high"]),
                "warning": len([a for a in alerts if a["severity"] == "warning"])
            },
            "top_categories": top_categories,
            "health_score": max(0, 100 - utilization.utilization_percent * 0.5),
            "next_payment": {
                "date": "2026-11-25",
                "amount": utilization.next_bill_amount,
                "days_remaining": utilization.days_to_bill
            },
            "timestamp": datetime.now().isoformat()
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting CC summary: {str(e)}")

@cc_router.get("/trend")
async def get_cc_trend(days: int = 30):
    """Get CC spending trend over time"""
    parser = get_parser()
    try:
        # Create date range
        trend_data = []
        
        for i in range(days):
            date = datetime.now() - timedelta(days=i)
            date_str = date.strftime("%Y-%m-%d")
            tx_file = parser.transactions_dir / f"{date_str}.md"
            
            daily_total = 0
            daily_transactions = []
            
            if tx_file.exists():
                try:
                    with open(tx_file, 'r') as f:
                        content = f.read()
                    
                    for line in content.split('\n'):
                        if '|' in line and 'Rp' in line:
                            parts = [p.strip() for p in line.split('|')]
                            if len(parts) >= 8:
                                tags = parts[7] if len(parts) > 7 else ""
                                if 'cc' in tags.lower() or 'CC' in line:
                                    amount_str = parts[3].replace('Rp', '').replace('.', '').strip()
                                    try:
                                        amount = int(amount_str)
                                        daily_total += amount
                                        daily_transactions.append({
                                            "description": parts[2],
                                            "amount": amount,
                                            "category": parts[5] if len(parts) > 5 else "Unknown"
                                        })
                                    except ValueError:
                                        continue
                except Exception as e:
                    print(f"Error reading {tx_file}: {e}")
            
            trend_data.append({
                "date": date_str,
                "daily_total": daily_total,
                "transaction_count": len(daily_transactions),
                "transactions": daily_transactions
            })
        
        # Sort by date ascending
        trend_data.sort(key=lambda x: x["date"])
        
        return trend_data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting CC trend: {str(e)}")
