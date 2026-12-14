#!/bin/bash
# CC Monitoring Dashboard Integration Script
# Run this script to automatically configure routing

echo "🔧 Configuring CC Monitoring Dashboard Routing..."

FRONTEND_PATH="$(pwd)"
SRC_PATH="$FRONTEND_PATH/src"

# Check if React Router is installed
if grep -q "react-router" package.json || grep -q "@remix-run/router" package.json; then
    echo "✅ React Router detected"
    
    # Find main routing file
    ROUTING_FILE=$(find "$SRC_PATH" -name "*.tsx" -o -name "*.jsx" -o -name "*.ts" -o -name "*.js" |         xargs grep -l "Router\|Routes\|Route" | head -1)
    
    if [ -n "$ROUTING_FILE" ]; then
        echo "📁 Found routing file: $ROUTING_FILE"
        
        # Check if CC route already exists
        if grep -q "cc-monitoring" "$ROUTING_FILE"; then
            echo "✅ CC Monitoring route already configured"
        else
            echo "🔧 Adding CC Monitoring route..."
            
            # Backup original file
            cp "$ROUTING_FILE" "$ROUTING_FILE.backup"
            
            # Add import for CCMonitoringDashboard
            if ! grep -q "CCMonitoringDashboard" "$ROUTING_FILE"; then
                sed -i "1s/^/import CCMonitoringDashboard from '.\/pages\/CCMonitoringDashboard';\n/" "$ROUTING_FILE"
            fi
            
            # Find routes array and add CC route
            # This is a simplified version - may need manual adjustment
            echo "⚠️ Manual configuration may be needed for:"
            echo "   - Adding import statement"
            echo "   - Adding route to routes array"
            echo "   - Adding navigation menu item"
            
            echo "\n📋 Manual steps:"
            echo "1. Add import: import CCMonitoringDashboard from './pages/CCMonitoringDashboard';"
            echo "2. Add route: { path: '/cc-monitoring', element: <CCMonitoringDashboard /> }"
            echo "3. Add navigation: { to: '/cc-monitoring', label: 'CC Monitoring', icon: <CreditCard /> }"
        fi
    else
        echo "❌ No routing file found. Manual configuration required."
    fi
else
    echo "⚠️ React Router not found. Manual configuration required."
fi

echo "\n🎯 Configuration complete!"
echo "Check $FRONTEND_PATH/src/config/cc-routing.ts for configuration details"
echo "Manual integration may be required based on your routing setup"
