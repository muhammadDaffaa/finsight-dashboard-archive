#!/bin/bash
# Finsight Dashboard - CC Monitoring Deployment Script

set -e

echo "🚀 Deploying CC Monitoring Dashboard..."

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check if running as expected
PROJECT_DIR="/home/raspi/Projects/FinsightDashboard"
if [ ! -d "$PROJECT_DIR" ]; then
    echo -e "${RED}❌ Project directory not found: $PROJECT_DIR${NC}"
    exit 1
fi

cd "$PROJECT_DIR"

echo -e "${YELLOW}📁 Project structure:${NC}"
echo "  Backend:  $(pwd)/backend/"
echo "  Frontend: $(pwd)/frontend/"

# Step 1: Check backend
echo -e "\n${YELLOW}🔧 Step 1: Checking backend...${NC}"
cd backend

if [ ! -f "main.py" ]; then
    echo -e "${RED}❌ Backend main.py not found${NC}"
    exit 1
fi

# Check if CC monitoring is integrated
if grep -q "cc_router" main.py; then
    echo -e "${GREEN}✅ CC router integrated in backend${NC}"
else
    echo -e "${RED}❌ CC router not found in backend${NC}"
    echo "  Run: python -c 'import sys; sys.path.insert(0, "."); exec(open("main.py").read())'"
    exit 1
fi

# Step 2: Check frontend
echo -e "\n${YELLOW}🔧 Step 2: Checking frontend...${NC}"
cd ../frontend

if [ ! -f "package.json" ]; then
    echo -e "${RED}❌ Frontend package.json not found${NC}"
    exit 1
fi

# Check if CC monitoring page exists
if [ -f "src/pages/cc-monitoring.astro" ]; then
    echo -e "${GREEN}✅ CC Monitoring page exists${NC}"
else
    echo -e "${RED}❌ CC Monitoring page not found${NC}"
    exit 1
fi

# Step 3: Build frontend
echo -e "\n${YELLOW}🔧 Step 3: Building frontend...${NC}"

# Check if node_modules exists
if [ ! -d "node_modules" ]; then
    echo -e "${YELLOW}⚠️  node_modules not found, installing dependencies...${NC}"
    npm install
fi

echo -e "${YELLOW}Building frontend (this may take a minute)...${NC}"
npm run build

if [ $? -eq 0 ]; then
    echo -e "${GREEN}✅ Frontend build successful${NC}"
else
    echo -e "${RED}❌ Frontend build failed${NC}"
    exit 1
fi

# Step 4: Start services
echo -e "\n${YELLOW}🔧 Step 4: Starting services...${NC}"

# Check if services are already running
BACKEND_PID=$(pgrep -f "python.*main.py")
FRONTEND_PID=$(pgrep -f "astro.*preview")

if [ -n "$BACKEND_PID" ]; then
    echo -e "${YELLOW}⚠️  Backend already running (PID: $BACKEND_PID)${NC}"
else
    echo -e "${YELLOW}Starting backend...${NC}"
    cd ../backend
    nohup python main.py > backend.log 2>&1 &
    BACKEND_PID=$!
    echo -e "${GREEN}✅ Backend started (PID: $BACKEND_PID)${NC}"
    echo "  Logs: $(pwd)/backend.log"
fi

if [ -n "$FRONTEND_PID" ]; then
    echo -e "${YELLOW}⚠️  Frontend already running (PID: $FRONTEND_PID)${NC}"
else
    echo -e "${YELLOW}Starting frontend preview...${NC}"
    cd ../frontend
    nohup npm run preview > frontend.log 2>&1 &
    FRONTEND_PID=$!
    echo -e "${GREEN}✅ Frontend started (PID: $FRONTEND_PID)${NC}"
    echo "  Logs: $(pwd)/frontend.log"
fi

# Step 5: Verify services
echo -e "\n${YELLOW}🔧 Step 5: Verifying services...${NC}"

sleep 3

# Check backend API
echo -e "${YELLOW}Checking backend API...${NC}"
# Check backend API
echo -e "${YELLOW}Checking backend API...${NC}"
if curl -s http://localhost:8000/api/cc/health | grep -q "utilization"; then
    echo -e "${GREEN}✅ Backend API responding with CC data${NC}"
    echo "  Test: curl -s http://localhost:8000/api/cc/health | jq .utilization"
else
    echo -e "${RED}❌ Backend API not responding with CC data${NC}"
    echo "  Debug: curl -v http://localhost:8000/api/cc/health"
fi
# Check frontend
echo -e "${YELLOW}Checking frontend...${NC}"
if curl -s http://localhost:4321/ > /dev/null; then
    echo -e "${GREEN}✅ Frontend responding${NC}"
    echo "  URL: http://localhost:4321/"
    echo "  CC Monitoring: http://localhost:4321/cc-monitoring"
else
    echo -e "${RED}❌ Frontend not responding${NC}"
fi

# Step 6: Summary
echo -e "\n${GREEN}🎯 DEPLOYMENT COMPLETE!${NC}"
echo ""
echo "📊 CC Monitoring Dashboard Status:"
echo "  • Backend API:      http://localhost:8000/api/cc/*"
echo "  • Frontend Home:    http://localhost:4321/"
echo "  • CC Dashboard:     http://localhost:4321/cc-monitoring"
echo ""
echo "📋 Quick Test Commands:"
echo "  curl http://localhost:8000/api/cc/utilization | jq ."
echo "  curl http://localhost:8000/api/cc/alerts | jq ."
echo ""
echo "🛑 To stop services:"
echo "  kill $BACKEND_PID $FRONTEND_PID"
echo ""
echo "📝 Logs:"
echo "  Backend:  $PROJECT_DIR/backend/backend.log"
echo "  Frontend: $PROJECT_DIR/frontend/frontend.log"
echo ""
echo "✅ CC Monitoring System is now LIVE!"
