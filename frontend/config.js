// API base URL. "/api/v1" works behind the bundled nginx proxy (docker compose, http://localhost:3000)
// and with `python3 serve.py` / any dev server that proxies /api. To call the API directly
// (e.g. opening index.html from another static server), set it to "http://localhost:8000/api/v1".
window.PAYLINK_CONFIG = { API_BASE: "/api/v1" };
