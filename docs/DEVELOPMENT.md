# Development checks

The portfolio preparation checks were run in a local Windows environment on 2026-11-19.

| Check | Result |
| --- | --- |
| Python unit suite (`python -m unittest discover -v`) | 70 passed |
| Mobile TypeScript check (`npm run typecheck`) | Passed |
| Mobile geolocation tests (`npm run test:geo`) | 5 passed |
| Docker Compose interpolation and syntax (`docker compose config --quiet`) | Passed with temporary placeholder values |

The Python test client dependency is listed in `api/requirements-dev.txt`. The FastAPI tests use Starlette's `TestClient`; install `httpx2` for the current Starlette test client. The running services are not required for the unit suite.

These checks do not validate a live PostGIS import, a physical-device GPS trip, a production network configuration, or citywide traffic accuracy. No device screenshot is included because the native collector was not run on a physical device during this preparation.
