#!/usr/bin/env bash
# tests/framework/test_cleanup_ports.sh: kill_port_listeners ends a host process that listens on a task port.
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/cleanup.sh
port=48765
python3 -c "import http.server,socketserver; socketserver.TCPServer(('127.0.0.1',$port), http.server.SimpleHTTPRequestHandler).serve_forever()" &
pid=$!
sleep 1
(exec 3<>"/dev/tcp/127.0.0.1/$port") || { echo "test server did not start"; exit 1; }
kill_port_listeners "$port"
sleep 1
if kill -0 "$pid" 2>/dev/null; then echo "listener still alive"; kill "$pid"; exit 1; fi
if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then echo "port $port still open"; exit 1; fi
echo "cleanup port test ok"
