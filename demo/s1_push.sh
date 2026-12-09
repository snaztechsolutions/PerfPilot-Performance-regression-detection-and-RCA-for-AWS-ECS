source "${DEMO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}/lib.sh"
cd "$DEMO_DIR"/checkout-api
sleep 0.6
type_cmd "git log --oneline -3"
sleep 0.7
type_cmd "git diff --stat HEAD~1 HEAD"
sleep 0.6
type_cmd "git diff HEAD~1 HEAD -- src/cache/redis_client.ts | tail -8"
sleep 1.0
type_cmd "git push origin main"
sleep 1.4
