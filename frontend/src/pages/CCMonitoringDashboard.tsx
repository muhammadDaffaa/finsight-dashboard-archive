// CC Monitoring Dashboard
// Dedicated page for credit card monitoring

import { useState, useEffect } from 'react';
import {
  Container,
  Grid,
  Typography,
  Box,
  Paper,
  Button,
  Card,
  CardContent,
  Alert,
} from '@mui/material';
import {
  CreditCard,
  Refresh,
  Download,
  Settings,
  TrendingUp,
  Warning,
} from '@mui/icons-material';

// Import CC monitoring widgets
import {
  CCUtilizationGauge,
  CCSpendingTrend,
  CCAlertsWidget,
} from '../components/cc-monitoring';

export default function CCMonitoringDashboard() {
  const [lastUpdated, setLastUpdated] = useState(new Date());
  const [loading, setLoading] = useState(false);
  const [summary, setSummary] = useState<any>(null);
  
  useEffect(() => {
    fetchSummary();
    
    // Auto-refresh every 5 minutes
    const interval = setInterval(() => {
      fetchSummary();
    }, 300000);
    
    return () => clearInterval(interval);
  }, []);
  
  const fetchSummary = async () => {
    try {
      const response = await fetch('/api/cc/summary');
      if (response.ok) {
        const data = await response.json();
        setSummary(data);
        setLastUpdated(new Date());
      }
    } catch (error) {
      console.error('Failed to fetch CC summary:', error);
    }
  };
  
  const handleRefresh = () => {
    setLoading(true);
    fetchSummary();
    setTimeout(() => setLoading(false), 1000);
  };
  
  const handleExportReport = async () => {
    try {
      const response = await fetch('/api/cc/health');
      if (response.ok) {
        const data = await response.json();
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `cc-health-report-${new Date().toISOString().split('T')[0]}.json`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        window.URL.revokeObjectURL(url);
      }
    } catch (error) {
      console.error('Failed to export report:', error);
    }
  };
  
  return (
    <Container maxWidth="xl" sx={{ py: 3 }}>
      {/* Header */}
      <Box mb={4}>
        <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
          <Box display="flex" alignItems="center" gap={2}>
            <CreditCard sx={{ fontSize: 40, color: 'primary.main' }} />
            <Box>
              <Typography variant="h4" fontWeight="bold">
                Credit Card Monitoring
              </Typography>
              <Typography variant="body2" color="text.secondary">
                Real-time tracking of credit card utilization, spending patterns, and alerts
              </Typography>
            </Box>
          </Box>
          
          <Box display="flex" gap={1}>
            <Button
              variant="outlined"
              startIcon={<Refresh />}
              onClick={handleRefresh}
              disabled={loading}
            >
              Refresh
            </Button>
            <Button
              variant="outlined"
              startIcon={<Download />}
              onClick={handleExportReport}
            >
              Export Report
            </Button>
            <Button
              variant="outlined"
              startIcon={<Settings />}
              onClick={() => console.log('Open settings')}
            >
              Settings
            </Button>
          </Box>
        </Box>
        
        {summary && (
          <Grid container spacing={2} mb={2}>
            <Grid item xs={12} sm={6} md={3}>
              <Paper sx={{ p: 2, textAlign: 'center' }}>
                <Typography variant="subtitle2" color="text.secondary">
                  Utilization
                </Typography>
                <Typography 
                  variant="h4" 
                  color={
                    summary.utilization.percent >= 60 ? 'error.main' :
                    summary.utilization.percent >= 50 ? 'warning.main' :
                    summary.utilization.percent >= 40 ? 'info.main' : 'success.main'
                  }
                >
                  {summary.utilization.percent.toFixed(1)}%
                </Typography>
                <Typography variant="caption">
                  {summary.utilization.percent >= 60 ? 'Critical' :
                   summary.utilization.percent >= 50 ? 'High' :
                   summary.utilization.percent >= 40 ? 'Warning' : 'Healthy'}
                </Typography>
              </Paper>
            </Grid>
            
            <Grid item xs={12} sm={6} md={3}>
              <Paper sx={{ p: 2, textAlign: 'center' }}>
                <Typography variant="subtitle2" color="text.secondary">
                  Available Credit
                </Typography>
                <Typography variant="h4">
                  Rp{summary.utilization.available.toLocaleString()}
                </Typography>
                <Typography variant="caption">
                  of Rp{summary.utilization.credit_limit.toLocaleString()} limit
                </Typography>
              </Paper>
            </Grid>
            
            <Grid item xs={12} sm={6} md={3}>
              <Paper sx={{ p: 2, textAlign: 'center' }}>
                <Typography variant="subtitle2" color="text.secondary">
                  Next Bill
                </Typography>
                <Typography variant="h4">
                  Rp{summary.utilization.next_bill.toLocaleString()}
                </Typography>
                <Typography variant="caption">
                  Due in {summary.utilization.days_to_bill} days
                </Typography>
              </Paper>
            </Grid>
            
            <Grid item xs={12} sm={6} md={3}>
              <Paper sx={{ p: 2, textAlign: 'center' }}>
                <Typography variant="subtitle2" color="text.secondary">
                  Active Alerts
                </Typography>
                <Typography 
                  variant="h4"
                  color={
                    summary.alerts.critical > 0 ? 'error.main' :
                    summary.alerts.high > 0 ? 'warning.main' :
                    summary.alerts.warning > 0 ? 'info.main' : 'success.main'
                  }
                >
                  {summary.alerts.count}
                </Typography>
                <Typography variant="caption">
                  {summary.alerts.critical > 0 && `${summary.alerts.critical} critical • `}
                  {summary.alerts.high > 0 && `${summary.alerts.high} high • `}
                  {summary.alerts.warning > 0 && `${summary.alerts.warning} warning`}
                </Typography>
              </Paper>
            </Grid>
          </Grid>
        )}
        
        <Typography variant="caption" color="text.secondary">
          Last updated: {lastUpdated.toLocaleTimeString()}
        </Typography>
      </Box>
      
      {/* Main Content */}
      <Grid container spacing={3}>
        {/* Left Column - Utilization & Alerts */}
        <Grid item xs={12} lg={4}>
          <Grid container spacing={3} direction="column">
            <Grid item>
              <CCUtilizationGauge />
            </Grid>
            
            <Grid item>
              <CCAlertsWidget autoRefresh={true} />
            </Grid>
            
            <Grid item>
              <Card>
                <CardContent>
                  <Typography variant="h6" gutterBottom>
                    <TrendingUp sx={{ mr: 1, verticalAlign: 'middle' }} />
                    Quick Tips
                  </Typography>
                  <ul style={{ paddingLeft: 20, margin: 0 }}>
                    <li>
                      <Typography variant="body2">
                        Keep utilization below 30% for optimal credit score
                      </Typography>
                    </li>
                    <li>
                      <Typography variant="body2">
                        Pay bill in full each month to avoid interest
                      </Typography>
                    </li>
                    <li>
                      <Typography variant="body2">
                        Set up payment reminders 7 days before due date
                      </Typography>
                    </li>
                    <li>
                      <Typography variant="body2">
                        Review category spending monthly for optimization
                      </Typography>
                    </li>
                  </ul>
                </CardContent>
              </Card>
            </Grid>
          </Grid>
        </Grid>
        
        {/* Right Column - Spending Trends */}
        <Grid item xs={12} lg={8}>
          <CCSpendingTrend timeRange="30d" />
          
          {/* Additional Insights */}
          <Box mt={3}>
            <Card>
              <CardContent>
                <Typography variant="h6" gutterBottom>
                  <Warning sx={{ mr: 1, verticalAlign: 'middle' }} />
                  CC Health Insights
                </Typography>
                
                {summary && summary.top_categories.length > 0 && (
                  <Box mb={2}>
                    <Typography variant="subtitle2" color="text.secondary" gutterBottom>
                      Top Spending Categories
                    </Typography>
                    <Grid container spacing={1}>
                      {summary.top_categories.map((category: any, index: number) => (
                        <Grid item xs={12} sm={4} key={index}>
                          <Paper sx={{ p: 1.5, textAlign: 'center' }}>
                            <Typography variant="body2" fontWeight="medium">
                              {category.category}
                            </Typography>
                            <Typography variant="h6">
                              {category.percentage.toFixed(1)}%
                            </Typography>
                            <Typography variant="caption" color="text.secondary">
                              Rp{category.amount.toLocaleString()}
                            </Typography>
                          </Paper>
                        </Grid>
                      ))}
                    </Grid>
                  </Box>
                )}
                
                {summary && (
                  <Alert 
                    severity={
                      summary.utilization.percent >= 60 ? 'error' :
                      summary.utilization.percent >= 50 ? 'warning' :
                      summary.utilization.percent >= 40 ? 'info' : 'success'
                    }
                  >
                    <Typography variant="subtitle2">
                      Current Status: {
                        summary.utilization.percent >= 60 ? 'Critical - Immediate action needed' :
                        summary.utilization.percent >= 50 ? 'High - Monitor closely' :
                        summary.utilization.percent >= 40 ? 'Warning - Consider reduction' : 'Healthy - Good credit management'
                      }
                    </Typography>
                    {summary.utilization.percent > 30 && (
                      <Typography variant="body2" sx={{ mt: 1 }}>
                        Target: Reduce utilization to &lt;30% by paying down Rp{
                          (summary.utilization.next_bill - (summary.utilization.credit_limit * 0.3)).toLocaleString()
                        }
                      </Typography>
                    )}
                  </Alert>
                )}
              </CardContent>
            </Card>
          </Box>
        </Grid>
      </Grid>
      
      {/* Footer */}
      <Box mt={4} pt={2} borderTop={1} borderColor="divider">
        <Typography variant="caption" color="text.secondary">
          CC Monitoring Dashboard • Data sourced from Vault Obsidian • 
          Updates in real-time • For monitoring purposes only
        </Typography>
      </Box>
    </Container>
  );
}
