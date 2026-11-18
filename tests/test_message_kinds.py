"""How a message sent mid-task is taken (agent/control.py kind_of; Lecture 4, slide 39). No model, no tokens."""
import unittest

from agent import control


class MessageKindTest(unittest.TestCase):
    def test_a_slash_command_is_always_what_it_says(self):
        self.assertEqual(control.kind_of("/replace book Maya on Tuesday instead"), "replace")
        self.assertEqual(control.kind_of("/add also book her hotel"), "add")
        self.assertEqual(control.kind_of("/replace what about Tuesday?"), "replace")

    def test_a_statement_that_replaces_or_adds_is_taken_that_way(self):
        self.assertEqual(control.kind_of("Instead of Tuesday use Wednesday"), "replace")
        self.assertEqual(control.kind_of("Actually, book Maya on the 13th"), "replace")
        self.assertEqual(control.kind_of("Also book her a hotel"), "add")
        self.assertEqual(control.kind_of("Maximum $400 for the rest"), "add")

    def test_a_question_about_the_work_is_queued_whatever_word_starts_it(self):
        for text in ("Actually, what is the status of Maya's trip?", "Also, how many bookings are pending?",
                     "Instead of waiting, can you tell me where you are?", "What is the status?"):
            with self.subTest(text=text):
                self.assertEqual(control.kind_of(text), "queue")

    def test_anything_else_waits_for_the_run_to_end(self):
        self.assertEqual(control.kind_of("Thanks, that looks good."), "queue")
        self.assertEqual(control.kind_of(""), "queue")
        self.assertEqual(control.kind_of(None), "queue")


if __name__ == "__main__":
    unittest.main()
