import json
import unittest

from codex_fleet.fleet_events import EventStream


def event(value):
    return json.dumps(value)


def completed(usage=None):
    return event({
        "type": "turn.completed",
        "usage": usage or {
            "input_tokens": 10,
            "cached_input_tokens": 3,
            "output_tokens": 4,
        },
    })


class EventStreamTests(unittest.TestCase):
    def test_transient_reconnect_is_never_a_completion(self):
        stream = EventStream()
        stream.feed(event({"type":"error","message":"Reconnecting... waiting for network"}))
        self.assertEqual(stream.finish(0)["reason"],"missing_completion")
        stream.feed(event({"type":"item.completed","item":{"type":"agent_message","text":"answer"}}))
        stream.feed(completed())
        result=stream.finish(0)
        self.assertEqual((result["status"], result["warnings"]),("completed",1))
        stream.feed(event({"type":"error","message":"Reconnecting... rate limit"}))
        self.assertEqual(stream.finish(0)["status"],"limited")
    def test_completed_uses_last_answer_and_counts_config_warnings(self):
        stream = EventStream()
        stream.feed(event({"type": "thread.started", "thread_id": "thread-1"}))
        stream.feed(event({"type": "turn.started"}))
        stream.feed(event({
            "type": "item.completed",
            "item": {"type": "agent_message", "text": "first"},
        }))
        stream.feed(event({
            "type": "item.completed",
            "item": {"type": "error", "message": "configuration warning"},
        }))
        stream.feed(event({
            "type": "item.completed",
            "item": {"type": "agent_message", "text": "last"},
        }))
        stream.feed(completed())
        result = stream.finish(0)
        self.assertEqual(result, {
            "status": "completed",
            "reason": "ok",
            "thread_id": "thread-1",
            "answer": "last",
            "usage": {
                "input_tokens": 10,
                "cached_input_tokens": 3,
                "output_tokens": 4,
            },
            "warnings": 1,
        })

    def test_nonzero_returncode_never_succeeds(self):
        stream = EventStream()
        stream.feed(completed())
        result = stream.finish(2)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["reason"], "nonzero_returncode")

    def test_missing_completion_never_succeeds(self):
        stream = EventStream()
        stream.feed(event({
            "type": "item.completed",
            "item": {"type": "agent_message", "text": "partial"},
        }))
        result = stream.finish(0)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["reason"], "missing_completion")

    def test_malformed_json_is_sticky_failure_without_raw_details(self):
        stream = EventStream()
        stream.feed("{not json: secret}")
        stream.feed(completed())
        result = stream.finish(0)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["reason"], "malformed_json")
        self.assertNotIn("secret", repr(result))

    def test_fatal_turn_failure_cannot_be_overwritten(self):
        stream = EventStream()
        stream.feed(event({
            "type": "turn.failed",
            "error": {"message": "sensitive backend detail"},
        }))
        stream.feed(completed())
        result = stream.finish(0)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["reason"], "fatal_error")
        self.assertNotIn("sensitive", repr(result))

    def test_explicit_error_rate_limit_stops_as_limited(self):
        stream = EventStream()
        stream.feed(event({
            "type": "error",
            "message": "Rate limit reached; private request detail",
        }))
        stream.feed(completed())
        result = stream.finish(1)
        self.assertEqual(result["status"], "limited")
        self.assertEqual(result["reason"], "model_limit")
        self.assertNotIn("private", repr(result))

    def test_generated_limit_text_is_not_an_error(self):
        stream = EventStream()
        stream.feed(event({
            "type": "item.completed",
            "item": {"type": "agent_message", "text": "Discuss rate limit and quota"},
        }))
        stream.feed(completed())
        self.assertEqual(stream.finish(0)["status"], "completed")

    def test_error_item_is_only_a_config_warning(self):
        stream = EventStream()
        stream.feed(event({
            "type": "item.completed",
            "item": {"type": "error", "message": "rate limit in config warning"},
        }))
        stream.feed(completed())
        result = stream.finish(0)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["warnings"], 1)

    def test_answer_is_bounded_by_utf8_bytes(self):
        stream = EventStream()
        stream.feed(event({
            "type": "item.completed",
            "item": {"type": "agent_message", "text": "é" * 600000},
        }))
        stream.feed(completed())
        answer = stream.finish(0)["answer"]
        self.assertLessEqual(len(answer.encode("utf-8")), 1024 * 1024)
        self.assertGreater(len(answer), 0)

    def test_precise_public_and_usage_types(self):
        stream = EventStream()
        with self.assertRaises(TypeError):
            stream.feed(1)
        with self.assertRaises(TypeError):
            stream.finish(False)
        stream.feed(event({
            "type": "turn.completed",
            "usage": {"input_tokens": True},
        }))
        result = stream.finish(0)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["reason"], "invalid_event")


if __name__ == "__main__":
    unittest.main()
