import re
from pathlib import Path

from django.test import SimpleTestCase

APP = Path(__file__).resolve().parent.parent


class ConfirmModalTests(SimpleTestCase):
    def test_no_native_confirm_dialogs(self):
        """Confirmations go through the modal (data-confirm / kickerConfirm), never the browser's confirm()."""
        offenders = []
        for path in list((APP / "templates").rglob("*.html")) + list((APP / "static").rglob("*.js")):
            if path.name == "confirm.js":
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"(?<![\w.])confirm\(", line):
                    offenders.append(f"{path.relative_to(APP)}:{n}")
        self.assertEqual(offenders, [])

    def test_base_loads_modal_script(self):
        self.assertIn("kicker/confirm.js", (APP / "templates/kicker/base.html").read_text(encoding="utf-8"))
