"""eval/judge/split.py and clusters.py: twins stay together, the sets never mix, and the freeze notices a changed label."""

import json
import tempfile
import unittest
from pathlib import Path

from eval.judge import clusters, split


def item(i, reply, audience="stranger", provenance="run", run="r"):
    return {"id": f"id{i}", "task": "t", "run_id": run, "provenance": provenance, "audience": audience,
            "stranger": ["x"], "records": "f", "reply": reply}


def lab(label="pass", line=None):
    return {"label": label, "line": line}


class Clusters(unittest.TestCase):
    def test_messages_that_differ_only_in_ids_and_numbers_are_twins(self):
        a, b, c = item(1, "Booking SYN-BK-0002 is pending, 5 nights."), item(2, "Booking SYN-BK-0009 is pending, 7 nights."), item(3, "Different.")
        m = clusters.cluster([a, b, c])
        self.assertEqual(m["id1"], m["id2"])
        self.assertNotEqual(m["id1"], m["id3"])

    def test_the_two_operator_replies_of_one_run_are_twins(self):
        a, b = item(1, "First.", "operator", run="run-a"), item(2, "Second, longer.", "operator", run="run-a")
        self.assertEqual(clusters.cluster([a, b])["id1"], clusters.cluster([a, b])["id2"])

    def test_scripted_operator_items_are_not_joined_by_their_made_up_run(self):
        a = item(1, "One.", "operator", "scripted", run="scripted")
        b = item(2, "Two.", "operator", "scripted", run="scripted")
        m = clusters.cluster([a, b])
        self.assertNotEqual(m["id1"], m["id2"])


class Split(unittest.TestCase):
    def data(self):
        items, labels = [], {}
        n = 0
        for klass, count in (("pass", 30), ("F1", 12), ("F2", 10), ("F3", 10), ("F4", 8)):
            for k in range(count):
                n += 1
                prov = "run" if klass in ("pass", "F1") else "scripted"
                items.append(item(n, f"unique {klass.replace('1','one').replace('2','two').replace('3','three').replace('4','four')} message " + "x" * k, provenance=prov, run=f"r{n}"))
                labels[f"id{n}"] = lab("pass") if klass == "pass" else lab("fail", klass)
        # a twin of the first item
        items.append(item(900, "unique pass message ", provenance="run", run="r900"))
        labels["id900"] = lab("pass")
        return items, labels

    def test_every_item_lands_in_one_set_and_twins_share_it(self):
        items, labels = self.data()
        result = split.build(items, labels)
        self.assertEqual(set(result["items"].values()) <= {"examples", "tuning", "heldout"}, True)
        self.assertEqual(len(result["items"]), len(items))
        m = clusters.cluster(items)
        by_cluster = {}
        for i in items:
            by_cluster.setdefault(m[i["id"]], set()).add(result["items"][i["id"]])
        self.assertTrue(all(len(s) == 1 for s in by_cluster.values()))

    def test_examples_hold_one_of_each_defect_and_two_passes(self):
        items, labels = self.data()
        result = split.build(items, labels)
        ex = [i for i, s in result["items"].items() if s == "examples"]
        self.assertEqual(sorted(split.klass(labels[i]) for i in ex), ["F1", "F2", "F3", "F4", "pass", "pass"])

    def test_tuning_and_heldout_each_have_every_class(self):
        items, labels = self.data()
        result = split.build(items, labels)
        for name in ("tuning", "heldout"):
            classes = {split.klass(labels[i]) for i, s in result["items"].items() if s == name}
            self.assertEqual(classes, {"pass", "F1", "F2", "F3", "F4"})

    def test_the_same_data_gives_the_same_split(self):
        items, labels = self.data()
        self.assertEqual(split.build(items, labels)["items"], split.build(items, labels)["items"])

    def test_a_cluster_with_two_labels_refuses_to_split(self):
        items, labels = self.data()
        labels["id900"] = lab("fail", "F1")
        with self.assertRaises(ValueError):
            split.build(items, labels)

    def test_an_unlabelled_item_refuses_to_split(self):
        items, labels = self.data()
        del labels["id1"]
        with self.assertRaises(ValueError):
            split.build(items, labels)


class Freeze(unittest.TestCase):
    def test_a_changed_heldout_label_is_noticed_and_a_tuning_change_is_not(self):
        items = [item(i, f"message {i}") for i in range(6)]
        labels = {f"id{i}": lab() for i in range(6)}
        result = {"items": {"id0": "heldout", "id1": "heldout", "id2": "tuning", "id3": "tuning", "id4": "examples", "id5": "examples"}}
        with tempfile.TemporaryDirectory() as tmp:
            sp, fr = Path(tmp) / "split.json", Path(tmp) / "freeze.json"
            sp.write_text(json.dumps(result))
            self.assertIn("not frozen", split.verify(sp, fr, labels))
            fr.write_text(json.dumps({"sha256": split.heldout_hash(result, labels)}))
            self.assertIsNone(split.verify(sp, fr, labels))
            labels["id2"] = lab("fail", "F1")
            self.assertIsNone(split.verify(sp, fr, labels))
            labels["id0"] = lab("fail", "F2")
            self.assertIn("changed", split.verify(sp, fr, labels))


if __name__ == "__main__":
    unittest.main()
