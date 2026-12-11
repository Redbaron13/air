import unittest

from pipeline.air.naming import place_title, validate_public_text


class NamingRule(unittest.TestCase):
    def test_place_labels_are_allowed(self):
        for name in (
            "Embark at East Orange Station",
            "ShopRite",
            "Milltown",
            "I-280",
            "East Orange",
        ):
            self.assertEqual(place_title(name), name)
            self.assertEqual(validate_public_text(f"{name} roof", role="description"), f"{name} roof")
            self.assertEqual(validate_public_text(f"{name}.jpg", role="filename"), f"{name}.jpg")

    def test_private_and_endorsement_text_is_excluded(self):
        for name in (
            "12 Main Street",
            "apartment 4",
            "40.7484, -73.9857",
            "aa:bb:cc:dd:ee:ff",
            "serial 1ZN3HAB",
            "setup code 4481",
            "ShopRite, our client",
            "endorsed by Milltown",
        ):
            with self.assertRaises(ValueError):
                place_title(name)

    def test_unlabeled_role_is_refused(self):
        with self.assertRaisesRegex(ValueError, "labeled as places"):
            validate_public_text("ShopRite", role="client")
