---
description: Run a SonarQube analysis and triage vulnerabilities, hotspots and bugs
---
1. Ensure SonarQube is up: `docker compose -f docker-compose.sonar.yml up -d` (first boot ~2 min).
2. Run `node harness/sonar.mjs` (it runs the tests for coverage, scans, and writes
   `reports/sonar-report.md`).
3. Read `reports/sonar-report.md`. Triage in this order: Vulnerabilities → Security hotspots → Bugs →
   Code smells.
4. For each finding: fix it in code. Only if it is a genuine false positive, explain why in your
   report (never silence it with a blanket exclusion in `sonar-project.properties`).
5. Run `npm run verify`, then `node harness/sonar.mjs --skip-tests` again and report the final table.
