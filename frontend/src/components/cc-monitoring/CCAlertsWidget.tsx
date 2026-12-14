// CC Alerts Widget
// Displays active CC monitoring alerts and recommendations

import { useEffect, useState } from 'react';
import {
  Card,
  CardContent,
  Typography,
  Box,
  Alert,
  AlertTitle,
  List,
  ListItem,
  ListItemIcon,
  ListItemText,
  Button,
  Chip,
} from '@mui/material';
import {
  Warning,
  Error,
  Info,
  CheckCircle,
  Payment,
  TrendingUp,
  Savings,
} from '@mui/icons-material';

interface CCAlert {
  severity: 'critical' | 'high' | 'warning' | 'info';
  type: 'utilization' | 'spending' | 'payment' | 'category';
  message: string;
  metric: string;
  value: any;
  threshold: any;
  triggered_at: string;
}

interface CCRecommendation {
  priority: 'high' | 'medium' | 'low';
  action: string;
  impact: string;
  estimated_time: string;
}

interface CCAlertsWidgetProps {
  autoRefresh?: boolean;
}

export default function CCAlertsWidget({ autoRefresh = true }: CCAlertsWidgetProps) {
  const [alerts, setAlerts] = useState<CCAlert[]>([]);
  const [recommendations, setRecommendations] = useState<CCRecommendation[]>([]);
  const [loading, setLoading] = useState(true);
  
  useEffect(() => {
    fetchAlerts();
    
    if (autoRefresh) {
      const interval = setInterval(fetchAlerts, 30000); // Refresh every 30 seconds
      return () => clearInterval(interval);
    }
  }, [autoRefresh]);
  
  const fetchAlerts = async () => {
    try {
      const response = await fetch('/api/cc/alerts');
      if (response.ok) {
        const data = await response.json();
        setAlerts(data);
        generateRecommendations(data);
      }
    } catch (error) {
      console.error('Failed to fetch CC alerts:', error);
    } finally {
      setLoading(false);
    }
  };
  
  const generateRecommendations = (alertsData: CCAlert[]) => {
    const recs: CCRecommendation[] = [];
    
    // Generate recommendations based on alerts
    alertsData.forEach(alert => {
      if (alert.type === 'utilization' && alert.severity === 'high') {
        recs.push({
          priority: 'high',
          action: 'Reduce CC utilization below 50%',
          impact: 'Improve credit score, reduce interest risk',
          estimated_time: '1-2 months'
        });
      }
      
      if (alert.type === 'payment' && alert.value <= 7) {
        recs.push({
          priority: 'high',
          action: `Prepare Rp${alert.threshold.toLocaleString()} for payment`,
          impact: 'Avoid late fees, maintain credit history',
          estimated_time: 'Immediate'
        });
      }
      
      if (alert.type === 'category' && alert.value > 50) {
        recs.push({
          priority: 'medium',
          action: `Review ${alert.metric} category spending`,
          impact: 'Optimize budget allocation',
          estimated_time: '1 week'
        });
      }
    });
    
    // Add general recommendations
    recs.push({
      priority: 'medium',
      action: 'Set up automatic payment for CC bill',
      impact: 'Never miss a payment, build credit history',
      estimated_time: '30 minutes'
    });
    
    recs.push({
      priority: 'low',
      action: 'Request credit limit increase',
      impact: 'Lower utilization percentage',
      estimated_time: '2-4 weeks'
    });
    
    setRecommendations(recs);
  };
  
  const getSeverityIcon = (severity: string) => {
    switch (severity) {
      case 'critical': return <Error />;
      case 'high': return <Warning />;
      case 'warning': return <Info />;
      default: return <CheckCircle />;
    }
  };
  
  const getSeverityColor = (severity: string) => {
    switch (severity) {
      case 'critical': return 'error';
      case 'high': return 'warning';
      case 'warning': return 'info';
      default: return 'success';
    }
  };
  
  const getAlertCounts = () => {
    return {
      critical: alerts.filter(a => a.severity === 'critical').length,
      high: alerts.filter(a => a.severity === 'high').length,
      warning: alerts.filter(a => a.severity === 'warning').length,
      total: alerts.length
    };
  };
  
  const counts = getAlertCounts();
  
  if (loading) {
    return (
      <Card sx={{ minWidth: 300, height: '100%' }}>
        <CardContent>
          <Typography variant="h6" gutterBottom>
            CC Alerts & Recommendations
          </Typography>
          <Box display="flex" justifyContent="center" alignItems="center" height={200}>
            <Typography>Loading alerts...</Typography>
          </Box>
        </CardContent>
      </Card>
    );
  }
  
  return (
    <Card sx={{ minWidth: 300, height: '100%' }}>
      <CardContent>
        <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
          <Typography variant="h6">
            CC Alerts & Recommendations
          </Typography>
          
          <Box display="flex" gap={1}>
            {counts.critical > 0 && (
              <Chip
                label={`${counts.critical} Critical`}
                color="error"
                size="small"
              />
            )}
            {counts.high > 0 && (
              <Chip
                label={`${counts.high} High`}
                color="warning"
                size="small"
              />
            )}
            {counts.warning > 0 && (
              <Chip
                label={`${counts.warning} Warning`}
                color="info"
                size="small"
              />
            )}
          </Box>
        </Box>
        
        {alerts.length === 0 ? (
          <Alert severity="success" sx={{ mb: 2 }}>
            <AlertTitle>All Clear</AlertTitle>
            No active CC alerts. Your credit card health looks good!
          </Alert>
        ) : (
          <Box mb={3}>
            <Typography variant="subtitle2" color="text.secondary" gutterBottom>
              Active Alerts ({counts.total})
            </Typography>
            <List dense>
              {alerts.map((alert, index) => (
                <ListItem key={index}>
                  <ListItemIcon>
                    {getSeverityIcon(alert.severity)}
                  </ListItemIcon>
                  <ListItemText
                    primary={alert.message}
                    secondary={`Triggered: ${new Date(alert.triggered_at).toLocaleTimeString()}`}
                  />
                </ListItem>
              ))}
            </List>
          </Box>
        )}
        
        <Box>
          <Typography variant="subtitle2" color="text.secondary" gutterBottom>
            Recommended Actions
          </Typography>
          <List dense>
            {recommendations.map((rec, index) => (
              <ListItem key={index}>
                <ListItemIcon>
                  {rec.priority === 'high' ? <Error color="error" /> :
                   rec.priority === 'medium' ? <Warning color="warning" /> :
                   <Info color="info" />}
                </ListItemIcon>
                <ListItemText
                  primary={rec.action}
                  secondary={
                    <Box component="span">
                      <Typography variant="caption" component="span">
                        Impact: {rec.impact} • 
                      </Typography>
                      <Typography variant="caption" component="span" sx={{ ml: 1 }}>
                        ETA: {rec.estimated_time}
                      </Typography>
                    </Box>
                  }
                />
              </ListItem>
            ))}
          </List>
        </Box>
        
        <Box mt={2} display="flex" gap={1}>
          <Button
            variant="outlined"
            size="small"
            startIcon={<Payment />}
            onClick={() => window.open('/api/cc/health', '_blank')}
          >
            Full Report
          </Button>
          <Button
            variant="outlined"
            size="small"
            startIcon={<TrendingUp />}
            onClick={fetchAlerts}
          >
            Refresh
          </Button>
        </Box>
        
        <Box mt={1}>
          <Typography variant="caption" color="text.secondary">
            Alerts auto-refresh every 30 seconds
          </Typography>
        </Box>
      </CardContent>
    </Card>
  );
}
