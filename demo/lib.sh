DEMO_DIR="${DEMO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
PS1X="\033[38;5;82m➜\033[0m  \033[38;5;51mperfpilot\033[0m \033[38;5;244m$\033[0m "
type_cmd() {
  printf "%b" "$PS1X"
  local s="$1"; local i
  for ((i=0;i<${#s};i++)); do printf "%s" "${s:$i:1}"; sleep 0.018; done
  printf "\n"; sleep 0.35
  eval "$s"
}
say() { printf "\033[38;5;244m%b\033[0m\n" "$1"; }
