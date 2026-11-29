"""
API landing page at `/`.

Browsers get a small HTML page (welcome, live status, links to the docs and the
UI, and every endpoint grouped by area). Clients asking for JSON get the same
information as JSON. The endpoint list is generated from the OpenAPI schema, so
it always matches the real API.
"""

from functools import lru_cache
from html import escape

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

from .views import check_database

METHODS = ("get", "post", "put", "patch", "delete")
TAG_ORDER = ["System", "Auth", "Warehouse", "Shuttle", "Dashboard", "Activity", "Users"]


@lru_cache(maxsize=1)
def endpoint_groups() -> list[tuple[str, list[dict]]]:
    from drf_spectacular.generators import SchemaGenerator

    schema = SchemaGenerator().get_schema(request=None, public=True)
    groups: dict[str, list[dict]] = {}
    for path, ops in schema.get("paths", {}).items():
        for method in METHODS:
            op = ops.get(method)
            if not op:
                continue
            tag = (op.get("tags") or ["Other"])[0]
            security = op.get("security")
            public = not security or security == [{}]
            groups.setdefault(tag, []).append(
                {"method": method.upper(), "path": path, "summary": op.get("summary", ""), "public": public}
            )
    order = {t: i for i, t in enumerate(TAG_ORDER)}
    return sorted(groups.items(), key=lambda kv: order.get(kv[0], 99))


def _frontend_url() -> str:
    explicit = getattr(settings, "FRONTEND_URL", "")
    if explicit:
        return explicit
    origins = getattr(settings, "CORS_ALLOWED_ORIGINS", [])
    return origins[0] if origins else ""


@require_GET
def home(request):
    db = check_database()
    healthy = db["status"] == "up"
    ui = _frontend_url()
    groups = endpoint_groups()

    if "application/json" in request.headers.get("Accept", "") and "text/html" not in request.headers.get("Accept", ""):
        return JsonResponse(
            {
                "service": "stackyard-api",
                "version": settings.APP_VERSION,
                "status": "ok" if healthy else "degraded",
                "links": {"docs": "/docs", "redoc": "/redoc", "openapi": "/openapi.json", "health": "/health/", "ui": ui},
                "endpoints": {tag: [f"{e['method']} {e['path']}" for e in items] for tag, items in groups},
            }
        )

    rows = []
    for tag, items in groups:
        lines = "".join(
            f'<li><span class="m m-{e["method"].lower()}">{e["method"]}</span>'
            f'<code>{escape(e["path"])}</code>'
            f'<span class="s">{escape(e["summary"])}</span>'
            f'{"<span class=pub>public</span>" if e["public"] else ""}</li>'
            for e in items
        )
        rows.append(f'<section><h3>{escape(tag)}</h3><ul>{lines}</ul></section>')

    status_label = "Operational" if healthy else "Database unavailable"
    db_detail = (
        f'{escape(db["engine"])} · {db.get("latency_ms", "–")} ms' if healthy else escape(db.get("error", ""))
    )
    ui_button = f'<a class="btn ghost" href="{escape(ui)}">Open the app →</a>' if ui else ""
    count = sum(len(items) for _, items in groups)

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Stackyard API</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' fill='%230f766e'/%3E%3Cg fill='%23fff'%3E%3Crect x='7' y='7' width='8' height='8'/%3E%3Crect x='17' y='7' width='8' height='8' opacity='.55'/%3E%3Crect x='7' y='17' width='8' height='8' opacity='.55'/%3E%3Crect x='17' y='17' width='8' height='8' opacity='.55'/%3E%3C/g%3E%3C/svg%3E" />
<style>
  :root {{ --bg:#fafafa; --card:#fff; --fg:#171717; --muted:#6b7280; --line:#e5e7eb; --teal:#0f766e;
          --ok:#15803d; --bad:#b91c1c; --get:#0f766e; --post:#1d4ed8; --patch:#b45309; --delete:#b91c1c; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg:#0a0a0a; --card:#141414; --fg:#f5f5f5; --muted:#a3a3a3; --line:#262626; --teal:#2dd4bf;
            --ok:#4ade80; --bad:#f87171; --get:#2dd4bf; --post:#60a5fa; --patch:#fbbf24; --delete:#f87171; }}
    .btn:not(.ghost) {{ color:#042f2e; }}
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--fg);
         font:14px/1.55 "IBM Plex Sans", ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
  code, .m {{ font-family: ui-monospace, "SFMono-Regular", Consolas, monospace; }}
  .wrap {{ max-width:960px; margin:0 auto; padding:40px 20px 60px; }}
  .brand {{ display:flex; align-items:center; gap:10px; }}
  .mark {{ display:grid; grid-template-columns:1fr 1fr; gap:3px; width:28px; height:28px; padding:6px; background:var(--teal); }}
  .mark i {{ background:#fff; opacity:.5; }} .mark i:first-child {{ opacity:1; }}
  .brand b {{ font-size:14px; }} .brand small {{ display:block; font-size:10px; letter-spacing:.14em; text-transform:uppercase; color:var(--muted); }}
  h1 {{ font-size:30px; line-height:1.2; letter-spacing:-.02em; margin:36px 0 8px; }}
  .lead {{ color:var(--muted); max-width:640px; margin:0; }}
  .status {{ display:inline-flex; align-items:center; gap:8px; margin-top:18px; padding:6px 10px; border:1px solid var(--line);
             background:var(--card); font-size:12px; }}
  .dot {{ width:8px; height:8px; background:{"var(--ok)" if healthy else "var(--bad)"}; }}
  .status small {{ color:var(--muted); }}
  .actions {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:22px; }}
  .btn {{ display:inline-flex; align-items:center; height:36px; padding:0 14px; font-weight:600; font-size:13px;
          text-decoration:none; background:var(--teal); color:#fff; border:1px solid var(--teal); }}
  .btn.ghost {{ background:transparent; color:var(--fg); border-color:var(--line); }}
  .btn:hover {{ opacity:.9; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:1px; margin-top:32px;
           background:var(--line); border:1px solid var(--line); }}
  .grid div {{ background:var(--card); padding:14px 16px; }}
  .grid b {{ display:block; font-size:12px; }} .grid span {{ color:var(--muted); font-size:12px; }}
  h2 {{ font-size:13px; letter-spacing:.14em; text-transform:uppercase; color:var(--muted); margin:40px 0 12px; }}
  section {{ border:1px solid var(--line); background:var(--card); margin-bottom:12px; }}
  h3 {{ margin:0; padding:10px 14px; font-size:13px; border-bottom:1px solid var(--line); }}
  ul {{ list-style:none; margin:0; padding:0; }}
  li {{ display:flex; align-items:center; gap:10px; padding:8px 14px; border-bottom:1px solid var(--line); flex-wrap:wrap; }}
  li:last-child {{ border-bottom:0; }}
  .m {{ min-width:52px; text-align:center; font-size:11px; font-weight:700; padding:2px 6px; border:1px solid currentColor; }}
  .m-get {{ color:var(--get); }} .m-post {{ color:var(--post); }} .m-patch, .m-put {{ color:var(--patch); }} .m-delete {{ color:var(--delete); }}
  li code {{ font-size:12.5px; }}
  .s {{ color:var(--muted); font-size:12.5px; flex:1; min-width:180px; }}
  .pub {{ font-size:10px; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); border:1px solid var(--line); padding:1px 6px; }}
  footer {{ margin-top:36px; color:var(--muted); font-size:12px; }}
  footer a {{ color:inherit; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="brand"><span class="mark"><i></i><i></i><i></i><i></i></span>
    <div><b>Stackyard</b><small>Warehouse API</small></div></div>

  <h1>Welcome to the Stackyard API</h1>
  <p class="lead">REST API for the Stackyard warehouse management system: a 5×5 floor with transfer
  point A1, pallet load and unload, shuttle status, the auditor dashboard, user administration and a
  full activity log. Explore and try every endpoint in the interactive docs.</p>

  <div class="status"><span class="dot"></span><b>{status_label}</b><small>{db_detail} · v{escape(settings.APP_VERSION)}</small></div>

  <div class="actions">
    <a class="btn" href="/docs">Open Swagger UI</a>
    <a class="btn ghost" href="/redoc">ReDoc reference</a>
    <a class="btn ghost" href="/openapi.json">OpenAPI JSON</a>
    {ui_button}
  </div>

  <div class="grid">
    <div><b>Authentication</b><span>Sign in with <code>POST /api/auth/login</code>; the session is an HttpOnly cookie (Bearer tokens also accepted).</span></div>
    <div><b>Roles</b><span>Admin, Auditor (read-only), Technician. Enforced on every endpoint.</span></div>
    <div><b>Errors</b><span>Always <code>{{"detail", "fieldErrors"}}</code> with a meaningful status code.</span></div>
    <div><b>Health</b><span><code>GET /health/</code> checks the API and its database.</span></div>
  </div>

  <h2>Endpoints · {count}</h2>
  {"".join(rows)}

  <footer>Stackyard · Django REST Framework · <a href="/health/">health</a> ·
  <a href="https://github.com/Sudip-Santra/stackyard-backend">source</a></footer>
</div>
</body>
</html>"""
    return HttpResponse(html, headers={"Cache-Control": "no-store"})
