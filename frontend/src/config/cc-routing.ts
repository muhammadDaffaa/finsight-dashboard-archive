// CC Monitoring Routing Configuration
// Add these imports and routes to your main routing file

import CCMonitoringDashboard from './pages/CCMonitoringDashboard';
import { CreditCard } from '@mui/icons-material';

// CC Monitoring Route Configuration
export const ccMonitoringRoute = {
  path: '/cc-monitoring',
  element: <CCMonitoringDashboard />,
  name: 'CC Monitoring',
  description: 'Credit card utilization and spending monitoring',
  icon: <CreditCard />,
  exact: true,
};

// Navigation Menu Item
export const ccNavigationItem = {
  to: '/cc-monitoring',
  label: 'CC Monitoring',
  icon: <CreditCard />,
  description: 'Track credit card spending & utilization',
  badge: 'NEW',
};

// Route Guard (optional - for authentication)
export const ccRouteGuard = {
  path: '/cc-monitoring',
  requiresAuth: true,
  allowedRoles: ['user', 'admin'],
  redirectTo: '/login',
};

// Usage Instructions:
// 1. Import these configurations in your main routing file
// 2. Add ccMonitoringRoute to your routes array
// 3. Add ccNavigationItem to your navigation menu
// 4. If using route guards, apply ccRouteGuard configuration
