"""
CC Monitoring Data Parser
Parse credit card data from Vault Obsidian
"""

import os
import re
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

from .models import (
    CCTransaction, CCUtilization, CCCategoryBreakdown, 
    CCSpendingTrend, CCMonitoringAlert, CCHealthReport
)


class CCParser:
    """Parse CC data from Vault Obsidian"""
    
    def __init__(self, vault_path: str):
        self.vault_path = Path(vault_path)
        self.hutang_file = self.vault_path / "liabilities" / "hutang.md"
        self.transactions_dir = self.vault_path / "transactions"
    
    def parse_cc_utilization(self) -> CCUtilization:
        """Parse CC utilization from hutang.md"""
        if not self.hutang_file.exists():
            raise FileNotFoundError(f"Hutang file not found: {self.hutang_file}")
        
        with open(self.hutang_file, 'r') as f:
            content = f.read()
        
        cc_data = {}
        lines = content.split('\n')
        
        for line in lines:
            # Match format seperti "Rp3.099.700" atau "Rp7.000.000"
            if "Credit Limit" in line:
                match = re.search(r'Rp([\d\.]+)', line)
                if match:
                    # Remove dots (thousand separators) and convert to int
                    amount_str = match.group(1).replace('.', '')
                    cc_data['credit_limit'] = int(amount_str)
            elif "Pending Charges" in line:
                match = re.search(r'Rp([\d\.]+)', line)
                if match:
                    amount_str = match.group(1).replace('.', '')
                    cc_data['pending_charges'] = int(amount_str)
            elif "Next Bill" in line:
                match = re.search(r'~?Rp([\d\.]+)', line)
                if match:
                    amount_str = match.group(1).replace('.', '')
                    cc_data['next_bill_amount'] = int(amount_str)
            elif "Utilization" in line:
                # Match format seperti "53.8%"
                match = re.search(r'([\d\.]+)%', line)
                if match:
                    cc_data['utilization_percent'] = float(match.group(1))
            elif "Available Credit" in line:
                match = re.search(r'Rp([\d\.]+)', line)
                if match:
                    amount_str = match.group(1).replace('.', '')
                    cc_data['available_credit'] = int(amount_str)
        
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
