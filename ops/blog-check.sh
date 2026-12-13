#!/bin/bash
set -euo pipefail
test -s index.html
test -s css/main.css
test -s js/boot.js
check_page() {
  local host="$1" port="$2" uri="$3" file="$4" protocol=https
  if [[ "$port" = 8080 ]]; then protocol=http; fi
  curl -q --noproxy '*' -fsS --max-time 8 --resolve "$host:$port:127.0.0.1" \
    -A 'Mozilla/5.0' "$protocol://$host:$port$uri" | cmp -s - "$file"
}
check_page www.tinylin.com 443 / index.html
check_page tinylin.com 443 / index.html
check_page www.tinylin.com 443 /css/main.css css/main.css
check_page tinylin.com 8080 / index.html
