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

echo "--- text files declare UTF-8 (else browsers show \"â€”\" for \"—\") ---"
# chk ignores the charset, so these compare the raw header instead.
for p in /robots.txt /llms.txt /sitemap.xml /about.md; do
  ct=$(curl -sS -o /dev/null -w '%{content_type}' "$B$p" | tr -d ' ' | tr 'A-Z' 'a-z')
  case "$ct" in *charset=utf-8*) r=yes ;; *) r="no ($ct)" ;; esac
  chk "$p is UTF-8" "yes" "$r"
done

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

echo "--- agent integration (Agent Readiness level 3) ---"
SKILL="/.well-known/agent-skills/ahy-consulting-website/SKILL.md"
chk "agent-skills index type"  "application/json" "$(curl -sS -o /dev/null -w '%{content_type}' "$B/.well-known/agent-skills/index.json")"
chk "agent-skills index valid" "yes" "$(json_has "$B/.well-known/agent-skills/index.json" "d['\$schema']=='https://schemas.agentskills.io/discovery/0.2.0/schema.json' and all(k in d['skills'][0] for k in ('name','type','description','url','digest'))")"
chk "SKILL.md type"            "text/markdown; charset=utf-8" "$(curl -sS -o /dev/null -w '%{content_type}' "$B$SKILL")"
chk "SKILL.md digest matches"  "yes" "$(python3 - "$B" "$SKILL" <<'EOF'
import hashlib, json, sys, urllib.request as u
b, s = sys.argv[1], sys.argv[2]
# Cloudflare blocks the default "Python-urllib" User-Agent with a 403.
get = lambda p: u.urlopen(u.Request(b + p, headers={"User-Agent": "curl/8 (validate-markdown.sh)"})).read()
d = json.loads(get("/.well-known/agent-skills/index.json"))
e = [x for x in d["skills"] if x["url"] == s][0]
print("yes" if e["digest"] == "sha256:" + hashlib.sha256(get(s)).hexdigest() else "no")
EOF
)"
chk "server card type"         "application/mcp-server-card+json" "$(curl -sS -o /dev/null -w '%{content_type}' "$B/mcp/server-card")"
chk "server card (.well-known)" "application/json" "$(curl -sS -o /dev/null -w '%{content_type}' "$B/.well-known/mcp/server-card.json")"
chk "server card valid"        "yes" "$(json_has "$B/mcp/server-card" "d['\$schema'].endswith('/server-card.schema.json') and d['remotes'][0]['url'].endswith('/mcp')")"
mcp () { curl -sS -X POST "$B/mcp" -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' -H 'MCP-Protocol-Version: 2025-11-25' "$@"; }
mcp_py () { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)" 2>/dev/null || echo "invalid"; }
chk "MCP initialize"           "2025-11-25" "$(mcp -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"validate","version":"1"}}}' | mcp_py "d['result']['protocolVersion']")"
chk "MCP notification -> 202"  "202" "$(mcp -o /dev/null -w '%{http_code}' -d '{"jsonrpc":"2.0","method":"notifications/initialized"}')"
chk "MCP tools/list"           "get_contact_info,get_page,list_pages,search_pages" "$(mcp -d '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | mcp_py "','.join(sorted(t['name'] for t in d['result']['tools']))")"
chk "MCP get_page about"       "yes" "$(mcp -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"get_page","arguments":{"page":"about"}}}' | mcp_py "'yes' if 'canonical: https://www.ahyconsulting.com/about' in d['result']['content'][0]['text'] else 'no'")"
chk "MCP get_page unknown"     "True" "$(mcp -d '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"get_page","arguments":{"page":"../robots.txt"}}}' | mcp_py "d['result'].get('isError')")"
chk "MCP search_pages"         "yes" "$(mcp -d '{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"search_pages","arguments":{"query":"hyva"}}}' | mcp_py "'yes' if '/hyva' in d['result']['content'][0]['text'] else 'no'")"
chk "MCP get_contact_info"     "yes" "$(mcp -d '{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"get_contact_info","arguments":{}}}' | mcp_py "'yes' if 'info@ahyconsulting.com' in d['result']['content'][0]['text'] else 'no'")"
chk "MCP GET -> 405"           "405" "$(curl -sS -o /dev/null -w '%{http_code}' "$B/mcp")"
chk "MCP foreign Origin -> 403" "403" "$(mcp -o /dev/null -w '%{http_code}' -H 'Origin: https://example.org' -d '{"jsonrpc":"2.0","id":7,"method":"ping"}')"
chk "api-catalog lists MCP"    "yes" "$(json_has "$B/.well-known/api-catalog" "any(x['anchor'].endswith('/mcp') for x in d['linkset'])")"

echo "--- content quality: every page's Markdown, as AI crawlers get it ---"
cq=$(python3 "$(dirname "$0")/check-agent-content.py" "$B")
echo "$cq" | grep -E '^  FAIL|^ +- ' || true
chk "all pages' Markdown clean" "FAILURES=0" "$(echo "$cq" | tail -1)"

echo "--- no leftover template text in component files (commented out or not) ---"
# Components are public URLs and are injected with their HTML comments, so
# AI tools that run JavaScript or open them directly read commented-out text.
LEFTOVER='lorem ipsum|Salman Bhai|Himesh|Startup template|Random file uploader|Starts at \$[0-9]'
bad=0
for f in "$(dirname "$0")/../site/components"/*.html; do
  n=$(basename "$f" .html)
  curl -sSL "$B/components/$n" | grep -qiE "$LEFTOVER" && { echo "    leftover in /components/$n"; bad=$((bad+1)); }
done
chk "no template leftovers" "0" "$bad"

echo; echo "PASS=$pass FAIL=$fail"; [ "$fail" -eq 0 ] || exit 1
