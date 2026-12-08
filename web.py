
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import HTMLResponse

from app import app, get_connection


@app.get("/api/inspectors")
def api_inspectors():
    try:
        with get_connection() as conn:
            rows = conn.execute("""
                SELECT DISTINCT BTRIM(inspector_name) AS name
                FROM pal_monitoring.material_record
                WHERE inspector_name IS NOT NULL
                  AND BTRIM(inspector_name) <> ''
                ORDER BY name
            """).fetchall()

        return [row["name"] for row in rows]

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/mattrack", response_class=HTMLResponse)
def mattrack_page():
    html_path = Path(__file__).with_name("DashboardUI.html")

    if not html_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="DashboardUI.html tidak ditemukan."
        )

    html = html_path.read_text(encoding="utf-8")

    bridge = r"""
<style>
#palEntryNew,
#palEntrySave,
#saveBtn,
.pal-entry-new,
[data-action="new"],
[data-action="edit-selected"],
[data-edit] {
    display: none !important;
}
</style>

<script>
(function () {
    let successHandler = null;
    let failureHandler = null;
    let runner;

    async function invoke(method) {
        try {
            const routes = {
                PAL6_getDashboardData: "/api/dashboard",
                PAL6_getInspectorOptions: "/api/inspectors"
            };

            const url = routes[method];

            if (!url) {
                throw new Error(
                    "Fitur tulis belum diaktifkan. Dashboard masih mode baca."
                );
            }

            const response = await fetch(url, {
                method: "GET",
                cache: "no-store"
            });

            const data = await response.json();

            if (!response.ok) {
                throw new Error(data.detail || "Gagal mengambil data.");
            }

            if (typeof successHandler === "function") {
                successHandler(data);
            }

        } catch (error) {
            const result = {
                message: error.message || String(error)
            };

            if (typeof failureHandler === "function") {
                failureHandler(result);
            } else {
                console.error(result.message);
            }
        }
    }

    runner = new Proxy({}, {
        get: function (_, property) {
            if (property === "withSuccessHandler") {
                return function (fn) {
                    successHandler = fn;
                    return runner;
                };
            }

            if (property === "withFailureHandler") {
                return function (fn) {
                    failureHandler = fn;
                    return runner;
                };
            }

            return function () {
                invoke(String(property));
            };
        }
    });

    window.google = window.google || {};
    window.google.script = window.google.script || {};
    window.google.script.run = runner;

})();
</script>
"""

    if "</head>" not in html.lower():
        raise HTTPException(
            status_code=500,
            detail="Tag HEAD tidak ditemukan dalam HTML."
        )

    position = html.lower().index("</head>")

    html = html[:position] + bridge + html[position:]

    return HTMLResponse(content=html)
