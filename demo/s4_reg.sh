source "${DEMO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}/lib.sh"
cd "$DEMO_DIR"
source "$DEMO_DIR/env.sh"
sleep 0.6
type_cmd "python3 detect_regression.py 5004253"
sleep 1.6
