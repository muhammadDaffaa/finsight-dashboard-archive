// CC Utilization Gauge Widget
// Displays real-time credit card utilization with color-coded alerts

import { useEffect, useState } from 'react';
import { Gauge, GaugeContainer } from '@mui/x-charts/Gauge';
import { Card, CardContent, Typography, Box, Alert, AlertTitle } from '@mui/material';
import { TrendingUp, TrendingDown, Warning } from '@mui/icons-material';

interface CCUtilizationData {
  percent: number;
  credit_limit: number;
  available: number;
  next_bill: number;
  days_to_bill: number;
}

interface CCUtilizationGaugeProps {
  data?: CCUtilizationData;
  loading?: boolean;
}

export default function CCUtilizationGauge({ data, loading = false }: CCUtilizationGaugeProps) {
  const [utilization, setUtilization] = useState<CCUtilizationData | null>(null);
  
  useEffect(() => {
    if (data) {
      setUtilization(data);
    } else {
      // Fetch data if not provided
      fetchCCUtilization();
    }
  }, [data]);
  
  const fetchCCUtilization = async () => {
    try {
      const response = await fetch('/api/cc/utilization');
      if (response.ok) {
        const data = await response.json();
        setUtilization({
          percent: data.utilization_percent,
          credit_limit: data.credit_limit,
          available: data.available_credit,
          next_bill: data.next_bill_amount,
          days_to_bill: data.days_to_bill
        });
      }
    } catch (error) {
      console.error('Failed to fetch CC utilization:', error);
    }
  };
  
  const getSeverity = (percent: number) => {
    if (percent >= 60) return 'critical';
    if (percent >= 50) return 'high';
    if (percent >= 40) return 'warning';
    return 'healthy';
  };
  
  const getColor = (percent: number) => {
    if (percent >= 60) return '#f44336'; // Red
    if (percent >= 50) return '#ff9800'; // Orange
    if (percent >= 40) return '#ffeb3b'; // Yellow
    return '#4caf50'; // Green
  };
  
  const getAlertMessage = (percent: number) => {
    if (percent >= 60) return 'Critical: Utilization ≥ 60% - Credit score risk';
    if (percent >= 50) return 'High: Utilization ≥ 50% - Monitor spending';
    if (percent >= 40) return 'Warning: Utilization ≥ 40% - Consider reduction';
    return 'Healthy: Utilization < 40% - Good for credit score';
  };
  
  if (loading || !utilization) {
    return (
      <Card sx={{ minWidth: 300, height: '100%' }}>
        <CardContent>
          <Typography variant="h6" gutterBottom>
            CC Utilization
          </Typography>
          <Box display="flex" justifyContent="center" alignItems="center" height={200}>
            <Typography>Loading CC data...</Typography>
          </Box>
        </CardContent>
      </Card>
    );
  }
  
  const severity = getSeverity(utilization.percent);
  const color = getColor(utilization.percent);
  const alertMessage = getAlertMessage(utilization.percent);
  
  return (
    <Card sx={{ minWidth: 300, height: '100%' }}>
      <CardContent>
        <Typography variant="h6" gutterBottom>
          Credit Card Utilization
          {utilization.days_to_bill <= 7 && (
            <Warning color="warning" sx={{ ml: 1, verticalAlign: 'middle' }} />
          )}
        </Typography>
        
        <Box display="flex" justifyContent="center" my={2}>
          <GaugeContainer
            width={200}
            height={150}
            startAngle={-110}
            endAngle={110}
            value={utilization.percent}
            max={100}
          >
            <Gauge
              value={utilization.percent}
              valueMin={0}
              valueMax={100}
              sx={{
                '& .MuiGauge-valueArc': {
                  fill: color,
                },
                '& .MuiGauge-referenceArc': {
                  fill: '#e0e0e0',
                },
              }}
            />
          </GaugeContainer>
        </Box>
        
        <Typography variant="h4" align="center" gutterBottom sx={{ color }}>
          {utilization.percent.toFixed(1)}%
        </Typography>
        
        <Box mb={2}>
          <Alert 
            severity={
              severity === 'critical' ? 'error' :
              severity === 'high' ? 'warning' :
              severity === 'warning' ? 'info' : 'success'
            }
            sx={{ mb: 1 }}
          >
            <AlertTitle>
              {severity === 'critical' ? 'Critical' :
               severity === 'high' ? 'High' :
               severity === 'warning' ? 'Warning' : 'Healthy'}
            </AlertTitle>
            {alertMessage}
          </Alert>
        </Box>
        
        <Box display="grid" gridTemplateColumns="repeat(2, 1fr)" gap={1}>
          <Box>
            <Typography variant="body2" color="text.secondary">
              Credit Limit
            </Typography>
            <Typography variant="body1" fontWeight="medium">
              Rp{utilization.credit_limit.toLocaleString()}
            </Typography>
          </Box>
          
          <Box>
            <Typography variant="body2" color="text.secondary">
              Available
            </Typography>
            <Typography variant="body1" fontWeight="medium">
              Rp{utilization.available.toLocaleString()}
            </Typography>
          </Box>
          
          <Box>
            <Typography variant="body2" color="text.secondary">
              Next Bill
            </Typography>
            <Typography variant="body1" fontWeight="medium">
              Rp{utilization.next_bill.toLocaleString()}
            </Typography>
          </Box>
          
          <Box>
            <Typography variant="body2" color="text.secondary">
              Due In
            </Typography>
            <Typography 
              variant="body1" 
              fontWeight="medium"
              color={utilization.days_to_bill <= 7 ? 'warning.main' : 'inherit'}
            >
              {utilization.days_to_bill} days
            </Typography>
          </Box>
        </Box>
        
        <Box mt={2}>
          <Typography variant="caption" color="text.secondary">
            Last updated: {new Date().toLocaleTimeString()}
          </Typography>
        </Box>
      </CardContent>
    </Card>
  );
}
