source "${DEMO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}/lib.sh"
cd "$DEMO_DIR/../agents/cloudwatch-metrics"
source "$DEMO_DIR/env.sh"
sleep 0.6
type_cmd "curl -s localhost:8080/ping"
echo; sleep 0.5
type_cmd "python3 invoke.py --endpoint http://localhost:8080 --cluster prod-ecs --period 60"
sleep 1.5
