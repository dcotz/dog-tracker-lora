# Local dashboard regression environment

Follow the [runner instructions](../README.md#dashboard-integration) from the repository root. The test-only [requirements](requirements.txt) cover the server and Playwright without installing device drivers. Keep them within the [service ranges](../../backend/tracking_service/requirements.txt). Installation needs internet access. Linux hosts missing browser libraries can use Playwright's documented system dependencies. CI uses the Ubuntu runner's installed Chrome via `DASHBOARD_BROWSER=chrome`. Unset that variable to use Playwright Chromium locally.

[DashboardCase](dashboard_host.py) runs the production FastAPI factory on an ephemeral IPv4 loopback socket. Each case owns a temporary SQLite directory. The receiver loop is replaced and discovery disabled. Packet injection schedules the real receiver handler on the database thread. Use only synthetic inputs. Browser tests block off-host page requests, so imagery is intentionally blank.

[API checks](test_backend_access.py) exercise guest and token access, Settings grants and read-only streams. [Browser checks](test_web_browser.py) exercise the served HTML, JavaScript and Leaflet. The [storage suite](../test_backend_history.py) also runs without dashboard dependencies.

These checks do not exercise startup scripts, LAN discovery, physical handsets, live tiles or radio delivery. Keep those in the [field checklist](../../apps/web/README.md#field-check).
