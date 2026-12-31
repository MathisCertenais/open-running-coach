"""Keep the Android beta scope stylesheet identical to the iOS one."""

from __future__ import annotations

import unittest
from pathlib import Path

MOBILE = Path(__file__).resolve().parents[2]


class ScopeParityTests(unittest.TestCase):
    def test_android_and_ios_hide_the_same_controls(self) -> None:
        """Both apps share one beta scope; a divergence would split the feature set."""
        ios = (MOBILE / "ios/CoachBeta/BetaScope.css").read_text(encoding="utf-8")
        android = (MOBILE / "android/app/src/main/assets/BetaScope.css").read_text(
            encoding="utf-8"
        )
        self.assertEqual(ios, android)


if __name__ == "__main__":
    unittest.main()
