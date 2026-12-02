#!/usr/bin/env bash
# Validate Markdown negotiation and check nothing else regressed.
#   ./tools/validate-markdown.sh                       # against production
#   ./tools/validate-markdown.sh http://127.0.0.1:8789 # against wrangler dev
B="${1:-https://www.ahyconsulting.com}"
CHROME="text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"
pass=0; fail=0
# Compare content types by media type only: Cloudflare omits the
# "; charset=utf-8" suffix in production that wrangler dev includes.
norm () { echo "${1%%;*}" | tr -d ' '; }
chk () { if [ "$(norm "$2")" = "$(norm "$3")" ]; then echo "  PASS  $1"; pass=$((pass+1));
         else echo "  FAIL  $1 -> expected [$2] got [$3]"; fail=$((fail+1)); fi; }
hdr () { curl -sS -D - -o /dev/null -H "Accept: $2" "$1" | grep -i "^$3" | tr -d '\r' | awk '{print $2}'; }

echo "Validating $B"
echo "--- markdown negotiation ---"
chk "/about serves markdown"  "text/markdown; charset=utf-8" "$(curl -sS -o /dev/null -w '%{content_type}' -H "Accept: text/markdown" "$B/about")"
chk "homepage serves markdown" "text/markdown; charset=utf-8" "$(curl -sS -o /dev/null -w '%{content_type}' -H "Accept: text/markdown" "$B/")"
chk "Vary: Accept on markdown" "Accept" "$(hdr "$B/about" "text/markdown" vary)"

echo "--- visitors unaffected ---"
chk "Chrome gets HTML"     "text/html; charset=utf-8" "$(curl -sS -o /dev/null -w '%{content_type}' -H "Accept: $CHROME" "$B/about")"
chk "no Accept gets HTML"  "text/html; charset=utf-8" "$(curl -sS -o /dev/null -w '%{content_type}' "$B/about")"
chk "Vary: Accept on HTML" "Accept" "$(hdr "$B/about" "$CHROME" vary)"

echo "--- no regressions ---"
chk "robots.txt"  "text/plain; charset=utf-8" "$(curl -sS -o /dev/null -w '%{content_type}' "$B/robots.txt")"
chk "sitemap.xml" "application/xml"            "$(curl -sS -o /dev/null -w '%{content_type}' "$B/sitemap.xml")"
chk "css asset"   "200" "$(curl -sS -o /dev/null -w '%{http_code}' "$B/css/main.css")"
chk "component"   "200" "$(curl -sSL -o /dev/null -w '%{http_code}' "$B/components/footer.html?v=1")"
chk "404 status"  "404" "$(curl -sS -o /tmp/_nf -w '%{http_code}' "$B/no-such-page-xyz")"
chk "404 has body" "yes" "$([ "$(wc -c < /tmp/_nf)" -gt 10000 ] && echo yes || echo no)"

echo "--- every page negotiates ---"
bad=0
for f in "$(dirname "$0")/../site"/*.md; do
  s=$(basename "$f" .md); p=$([ "$s" = "index" ] && echo "/" || echo "/$s")
  ct=$(curl -sS -o /dev/null -w '%{content_type}' -H "Accept: text/markdown" "$B$p")
  [ "$ct" = "text/markdown; charset=utf-8" ] || { echo "    miss $p -> $ct"; bad=$((bad+1)); }
done
chk "all pages serve markdown" "0" "$bad"

echo "--- agent discovery (Agent Readiness level 2) ---"
json_has () { curl -sS "$1" | python3 -c "import json,sys; d=json.load(sys.stdin); print('yes' if $2 else 'no')" 2>/dev/null || echo "invalid json"; }
chk "api-catalog type"        "application/linkset+json" "$(curl -sS -o /dev/null -w '%{content_type}' "$B/.well-known/api-catalog")"
chk "api-catalog linkset"     "yes" "$(json_has "$B/.well-known/api-catalog" "d['linkset'][0]['service-desc'][0]['href']")"
chk "api-catalog HEAD"        "200" "$(curl -sS -I -o /dev/null -w '%{http_code}' "$B/.well-known/api-catalog")"
chk "openapi.json is 3.1"     "yes" "$(json_has "$B/openapi.json" "d['openapi'].startswith('3.1') and d['paths']")"
chk "llms.txt"                "text/plain; charset=utf-8" "$(curl -sS -o /dev/null -w '%{content_type}' "$B/llms.txt")"
chk "auth.md type"            "text/markdown; charset=utf-8" "$(curl -sS -o /dev/null -w '%{content_type}' "$B/auth.md")"
chk "auth.md H1"              "# auth.md" "$(curl -sS "$B/auth.md" | head -1 | tr -d '\r')"
chk "/auth stays 404"         "404" "$(curl -sS -o /dev/null -w '%{http_code}' -H 'Accept: text/markdown' "$B/auth")"
links=$(curl -sS -D - -o /dev/null "$B/" | grep -i '^link:' | tr -d '\r')
chk "Link: api-catalog on /"  "1" "$(echo "$links" | grep -c 'rel="api-catalog"')"
chk "Link: markdown on /"     "1" "$(echo "$links" | grep -c 'index.md>; rel="alternate"; type="text/markdown"')"
chk "Link on /about"          "1" "$(curl -sS -D - -o /dev/null "$B/about" | grep -i '^link:' | grep -c 'about.md>; rel="alternate"')"
bad=0
for u in $(echo "$links" | grep -oE '<[^>]+>' | tr -d '<>'); do
  c=$(curl -sS -o /dev/null -w '%{http_code}' "$u"); [ "$c" = "200" ] || { echo "    broken $u -> $c"; bad=$((bad+1)); }
done
chk "every Link target is 200" "0" "$bad"

echo; echo "PASS=$pass FAIL=$fail"; [ "$fail" -eq 0 ] || exit 1
