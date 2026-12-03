from __future__ import annotations

import typing
import unittest

from gzw_data import datasets


class GeneratedDatasetTests(unittest.TestCase):
    def test_names_are_unique_sorted_and_match_the_literal(self) -> None:
        names = datasets.DATASET_NAMES
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(list(names), sorted(names))
        self.assertEqual(set(typing.get_args(datasets.DatasetName)), set(names))

    def test_known_datasets_are_present(self) -> None:
        for name in ("weapons", "ammo", "iron_sight", "receiver"):
            self.assertIn(name, datasets.DATASET_NAMES)

    def test_every_dataset_has_a_record_type_with_id_and_name(self) -> None:
        self.assertEqual(set(datasets.RECORD_TYPES), set(datasets.DATASET_NAMES))
        for name, record_type in datasets.RECORD_TYPES.items():
            hints = typing.get_type_hints(record_type)
            self.assertIn("id", hints, name)
            self.assertIn("name", hints, name)
            self.assertEqual(typing.get_type_hints(record_type)["id"], str)

    def test_record_types_describe_real_fields(self) -> None:
        hints = typing.get_type_hints(datasets.RECORD_TYPES["weapons"])
        self.assertEqual(hints["caliber"], str)


if __name__ == "__main__":
    unittest.main()
