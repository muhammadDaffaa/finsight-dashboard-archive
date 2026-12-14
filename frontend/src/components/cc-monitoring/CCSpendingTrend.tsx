// CC Spending Trend Widget
// Shows 30-day CC spending trend with category breakdown

import { useEffect, useState } from 'react';
import {
  Card,
  CardContent,
  Typography,
  Box,
  Select,
  MenuItem,
  FormControl,
  InputLabel,
} from '@mui/material';
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
} from 'recharts';

interface CCSpendingData {
  date: string;
  daily_total: number;
  transactions: Array<{
    description: string;
    amount: number;
    category: string;
  }>;
}

interface CCCategoryData {
  category: string;
  amount: number;
  percentage: number;
  transaction_count: number;
}

interface CCSpendingTrendProps {
  timeRange?: '7d' | '30d' | '90d';
}

export default function CCSpendingTrend({ timeRange = '30d' }: CCSpendingTrendProps) {
  const [trendData, setTrendData] = useState<CCSpendingData[]>([]);
  const [categoryData, setCategoryData] = useState<CCCategoryData[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedRange, setSelectedRange] = useState(timeRange);
  
  const COLORS = ['#0088FE', '#00C49F', '#FFBB28', '#FF8042', '#8884D8'];
  
  useEffect(() => {
    fetchSpendingData();
  }, [selectedRange]);
  
  const fetchSpendingData = async () => {
    setLoading(true);
    try {
      // Fetch trend data
      const trendResponse = await fetch(`/api/cc/trend?days=${selectedRange === '7d' ? 7 : selectedRange === '30d' ? 30 : 90}`);
      if (trendResponse.ok) {
        const trend = await trendResponse.json();
        setTrendData(trend);
      }
      
      // Fetch category breakdown
      const categoryResponse = await fetch('/api/cc/breakdown');
      if (categoryResponse.ok) {
        const categories = await categoryResponse.json();
        setCategoryData(categories.slice(0, 5)); // Top 5 categories
      }
    } catch (error) {
      console.error('Failed to fetch CC spending data:', error);
    } finally {
      setLoading(false);
    }
  };
  
  const formatCurrency = (amount: number) => {
    return `Rp${amount.toLocaleString()}`;
  };
  
  const getTimeRangeLabel = (range: string) => {
    switch (range) {
      case '7d': return '7 Days';
      case '30d': return '30 Days';
      case '90d': return '90 Days';
      default: return '30 Days';
    }
  };
  
  if (loading) {
    return (
      <Card sx={{ minWidth: 400, height: '100%' }}>
        <CardContent>
          <Typography variant="h6" gutterBottom>
            CC Spending Trend
          </Typography>
          <Box display="flex" justifyContent="center" alignItems="center" height={300}>
            <Typography>Loading spending data...</Typography>
          </Box>
        </CardContent>
      </Card>
    );
  }
  
  return (
    <Card sx={{ minWidth: 400, height: '100%' }}>
      <CardContent>
        <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
          <Typography variant="h6">
            CC Spending Trend
          </Typography>
          
          <FormControl size="small" sx={{ minWidth: 120 }}>
            <InputLabel>Time Range</InputLabel>
            <Select
              value={selectedRange}
              label="Time Range"
              onChange={(e) => setSelectedRange(e.target.value)}
            >
              <MenuItem value="7d">7 Days</MenuItem>
              <MenuItem value="30d">30 Days</MenuItem>
              <MenuItem value="90d">90 Days</MenuItem>
            </Select>
          </FormControl>
        </Box>
        
        <Box mb={3}>
          <Typography variant="subtitle2" color="text.secondary" gutterBottom>
            Daily Spending Trend
          </Typography>
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={trendData}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" />
              <YAxis 
                tickFormatter={(value) => `Rp${(value / 1000).toFixed(0)}k`}
              />
              <Tooltip 
                formatter={(value) => [`Rp${Number(value).toLocaleString()}`, 'Amount']}
                labelFormatter={(label) => `Date: ${label}`}
              />
              <Legend />
              <Line
                type="monotone"
                dataKey="daily_total"
                name="Daily Total"
                stroke="#8884d8"
                activeDot={{ r: 8 }}
              />
            </LineChart>
          </ResponsiveContainer>
        </Box>
        
        <Box>
          <Typography variant="subtitle2" color="text.secondary" gutterBottom>
            Spending by Category (Top 5)
          </Typography>
          <Box display="flex">
            <Box flex={1}>
              <ResponsiveContainer width="100%" height={200}>
                <PieChart>
                  <Pie
                    data={categoryData}
                    cx="50%"
                    cy="50%"
                    labelLine={false}
                    label={({ category, percentage }) => `${category}: ${percentage.toFixed(1)}%`}
                    outerRadius={80}
                    fill="#8884d8"
                    dataKey="amount"
                  >
                    {categoryData.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip 
                    formatter={(value) => [`Rp${Number(value).toLocaleString()}`, 'Amount']}
                  />
                </PieChart>
              </ResponsiveContainer>
            </Box>
            
            <Box flex={1} pl={2}>
              {categoryData.map((category, index) => (
                <Box key={category.category} mb={1}>
                  <Box display="flex" justifyContent="space-between" alignItems="center">
                    <Typography variant="body2">
                      <Box
                        component="span"
                        sx={{
                          display: 'inline-block',
                          width: 12,
                          height: 12,
                          backgroundColor: COLORS[index % COLORS.length],
                          borderRadius: '50%',
                          mr: 1,
                        }}
                      />
                      {category.category}
                    </Typography>
                    <Typography variant="body2" fontWeight="medium">
                      {category.percentage.toFixed(1)}%
                    </Typography>
                  </Box>
                  <Typography variant="caption" color="text.secondary">
                    Rp{category.amount.toLocaleString()} • {category.transaction_count} transactions
                  </Typography>
                </Box>
              ))}
            </Box>
          </Box>
        </Box>
        
        {trendData.length > 0 && (
          <Box mt={2}>
            <Typography variant="caption" color="text.secondary">
              Total: Rp{trendData.reduce((sum, day) => sum + day.daily_total, 0).toLocaleString()} • 
              Average: Rp{Math.round(trendData.reduce((sum, day) => sum + day.daily_total, 0) / trendData.length).toLocaleString()}/day
            </Typography>
          </Box>
        )}
      </CardContent>
    </Card>
  );
}
