#!/bin/bash
# Dev vs Prod separation
MODE=${1:-dev}
if [ "$MODE" = "dev" ]; then
  cp .env.dev .env && echo "DEV mode active (.env.dev applied)"
elif [ "$MODE" = "prod" ]; then
  cp .env.prod .env && echo "PROD mode active (.env.prod applied)"
else
  echo "Usage: ./switch-env.sh [dev|prod]"
fi
