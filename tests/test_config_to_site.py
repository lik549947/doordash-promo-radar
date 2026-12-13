import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build


class ConfigDrivesSiteTest(unittest.TestCase):
    def test_provider_rename_changes_generated_pages(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / "site.ilang"
            config.write_text(
                """ILANG
TYPE:config PROJECT:Fixture LANG:en-US
::STATE{@SITE, brand:Fixture Brand, base_url:https://fixture.example}
::MODULE{PROVIDERS|title:Providers}
fixture | Fixture Provider | https://fixture.example/ | https://fixture.example/offers/
""",
                encoding="utf-8",
            )
            data = root / "offers.json"
            data.write_text(json.dumps({"generated_at": "2026-11-28T00:00:00+00:00", "providers": []}), encoding="utf-8")
            output = root / "site"

            with (
                patch.object(build, "CONFIG", config),
                patch.object(build, "DATA", data),
                patch.object(build, "GUIDES", root / "guides.json"),
                patch.object(build, "OUT", output),
                patch.object(build, "MIN_INDEXABLE_PAGES", 8),
                patch.object(build, "add_body_links"),
                patch.object(build, "validate_homepage"),
            ):
                build.main()

            provider_page = (output / "fixture" / "index.html").read_text(encoding="utf-8")
            home_page = (output / "index.html").read_text(encoding="utf-8")
            sitemap = (output / "sitemap.xml").read_text(encoding="utf-8")
            self.assertIn("Fixture Provider official offers", provider_page)
            self.assertNotIn("Fixture Provider", home_page)
            self.assertEqual(sitemap.count("<loc>"), 8)
            for path in (
                "doordash-late-delivery",
                "doordash-cancel-order-refund",
                "doordash-missing-item-refund",
            ):
                self.assertIn(f"<loc>https://fixture.example/{path}/</loc>", sitemap)
                self.assertTrue((output / path / "index.html").is_file())
            for path in (
                "doordash-late-delivery-report",
                "doordash-canceled-order-refund",
                "doordash-missed-delivery-refund",
            ):
                self.assertNotIn(f"<loc>https://fixture.example/{path}/</loc>", sitemap)
                self.assertFalse((output / path / "index.html").exists())
            self.assertNotIn("<loc>https://fixture.example/fixture/</loc>", sitemap)
            for slug in ("about", "privacy-policy", "contact"):
                self.assertIn(f"<loc>https://fixture.example/{slug}/</loc>", sitemap)


if __name__ == "__main__":
    unittest.main()
