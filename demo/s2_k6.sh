source "${DEMO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}/lib.sh"
cd "$DEMO_DIR"
sleep 0.6
type_cmd "curl -s localhost:8081/health"
echo
sleep 0.5
type_cmd "./k6 run --vus 10 --duration 18s --summary-export=current-summary.json load.js"
sleep 1.2
