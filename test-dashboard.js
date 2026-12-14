
// Test if dashboard can read the liability data
console.log("🎯 Testing dashboard liability data...");

// Try to fetch from API
async function testAPIs() {
    const endpoints = [
        'http://localhost:8000/api/liabilities/direct',
        'http://localhost:8000/api/health',
        '/api/assets/liabilities',
        'http://localhost:8000/api/summary'
    ];
    
    for (const endpoint of endpoints) {
        try {
            const response = await fetch(endpoint);
            const data = await response.json();
            console.log(`✅ ${endpoint}:`, data);
            
            if (data.total_liabilities) {
                console.log(`💰 TOTAL LIABILITIES: Rp${data.total_liabilities.toLocaleString('id-ID')}`);
            }
        } catch (error) {
            console.log(`❌ ${endpoint}:`, error.message);
        }
    }
}

// Also check localStorage/cache
console.log("Checking browser storage...");
console.log("localStorage keys:", Object.keys(localStorage));

// Run tests
testAPIs();

// Show current page data
console.log("Current page URL:", window.location.href);
console.log("Page title:", document.title);

// Check for any liability elements on page
const liabilityElements = document.querySelectorAll('[class*="liabilit"], [id*="liabilit"], [data-testid*="liabilit"]');
console.log(`Found ${liabilityElements.length} liability-related elements on page`);
