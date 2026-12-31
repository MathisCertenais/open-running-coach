"""Exercise the beta stylesheet against the repository's actual web markup."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CHROME = Path(
    os.environ.get(
        "CHROME_BIN", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    )
)


@unittest.skipUnless(CHROME.is_file(), "Set CHROME_BIN to run the browser test")
class BetaScopeTests(unittest.TestCase):
    def test_allowed_and_excluded_controls(self) -> None:
        """The retained navigation remains visible and excluded controls are hidden."""
        markup = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
        css = (ROOT / "mobile/ios/CoachBeta/BetaScope.css").read_text(encoding="utf-8")
        markup = re.sub(r"<script\b[^>]*>.*?</script>", "", markup, flags=re.I | re.S)
        markup = re.sub(r"<link\b[^>]*>", "", markup, flags=re.I)
        checks = """
            const hidden = [
              '[data-goto="fuel"]', '[data-goto="stats"]',
              '[data-goto="heatmap"]', '[data-goto="goals"]',
              '[data-goto="profile"]', '[data-goto="roster"]',
              '[data-category="nutrition"]', '[data-category="workout"]',
              '#wger-panel'
            ];
            const visible = [
              '.m-tab[data-view="home"]', '.m-tab[data-view="activities"]',
              '.m-tab[data-view="coaching"]', '.m-tab[data-view="planner"]',
              '[data-goto="records"]', '[data-goto="import"]',
              '[data-category="running"]', '[data-tab="splits"]',
              '[data-tab="laps"]', '[data-tab="zones"]', '[data-tab="gap"]'
            ];
            const failures = [];
            for (const [selectors, expected] of [[hidden, 'none'], [visible, 'visible']]) {
              for (const selector of selectors) {
                const element = document.querySelector(selector);
                if (!element || (getComputedStyle(element).display === 'none') !== (expected === 'none')) {
                  failures.push(selector);
                }
              }
            }
            document.body.insertAdjacentHTML('beforeend',
              '<output id="beta-scope-result">' + (failures.join(',') || 'PASS') + '</output>');
        """
        page = markup.replace("</head>", f"<style>{css}</style></head>")
        page = page.replace("</body>", f"<script>{checks}</script></body>")
        with tempfile.TemporaryDirectory(prefix="coach-beta-test-") as temp:
            path = Path(temp) / "index.html"
            output = Path(temp) / "result.html"
            path.write_text(page, encoding="utf-8")
            with output.open("w", encoding="utf-8") as rendered:
                process = subprocess.Popen(
                    [
                        str(CHROME),
                        "--headless",
                        "--disable-gpu",
                        "--disable-extensions",
                        "--no-first-run",
                        f"--user-data-dir={temp}/profile",
                        "--dump-dom",
                        path.as_uri(),
                    ],
                    stdout=rendered,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                try:
                    deadline = time.monotonic() + 30
                    html = ""
                    while time.monotonic() < deadline:
                        html = output.read_text(encoding="utf-8")
                        if "</html>" in html or process.poll() is not None:
                            break
                        time.sleep(0.1)
                finally:
                    if process.poll() is None:
                        os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=10)
        self.assertIn('<output id="beta-scope-result">PASS</output>', html)


if __name__ == "__main__":
    unittest.main()
