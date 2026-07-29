import unittest

from xunfei_playground.response_parser import V35StreamState


class V35ResponseParserTests(unittest.TestCase):
    def test_collects_lifecycle_output_ids_and_timing(self):
        state = V35StreamState(
            started_at=100.0,
            chat_id="request-chat",
            trace_id="request-trace",
        )
        state.consume(
            {
                "event": {"type": "RUN_STARTED", "code": 0},
                "chatId": "response-chat",
            },
            received_at=100.1,
        )
        state.consume(
            {
                "event": {"type": "THINKING_CONTENT"},
                "choices": [{"delta": {"reasoningContent": "先分析。"}}],
            },
            received_at=100.5,
        )
        state.consume(
            {
                "event": {"type": "TEXT_MESSAGE_CONTENT"},
                "choices": [
                    {
                        "delta": {"content": "这是回答。"},
                        "finishReason": "stop",
                    }
                ],
            },
            received_at=101.0,
        )
        state.consume(
            {"event": {"type": "RUN_FINISHED"}},
            received_at=102.0,
        )

        snapshot = state.snapshot(now=102.0)
        self.assertEqual(snapshot["answer"], "这是回答。")
        self.assertEqual(snapshot["reasoning"], "先分析。")
        self.assertEqual(snapshot["chatId"], "response-chat")
        self.assertEqual(snapshot["traceId"], "request-trace")
        self.assertEqual(snapshot["finishReason"], "stop")
        self.assertEqual(snapshot["currentEvent"], "RUN_FINISHED")
        self.assertEqual(snapshot["eventCount"], 4)
        self.assertEqual(snapshot["timing"]["firstOutputMs"], 500)
        self.assertEqual(snapshot["timing"]["totalMs"], 2000)
        self.assertTrue(snapshot["completed"])

    def test_tracks_tool_call_arguments_result_and_elapsed_time(self):
        state = V35StreamState(started_at=10.0)
        state.consume(
            {
                "event": {"type": "TOOL_CALL_START"},
                "tools": [{"toolName": "search", "toolCode": "medical_search"}],
            },
            received_at=10.5,
        )
        state.consume(
            {
                "event": {"type": "TOOL_CALL_ARGS"},
                "tools": [
                    {
                        "toolName": "search",
                        "toolCode": "medical_search",
                        "args": {"query": "头疼"},
                    }
                ],
            },
            received_at=10.7,
        )
        state.consume(
            {
                "event": {"type": "TOOL_CALL_RESULT"},
                "tools": [
                    {
                        "toolName": "search",
                        "response": {"hits": 2},
                    }
                ],
            },
            received_at=11.0,
        )

        tool = state.snapshot(now=11.0)["tools"][0]
        self.assertEqual(tool["toolName"], "search")
        self.assertEqual(tool["args"], {"query": "头疼"})
        self.assertEqual(tool["response"], {"hits": 2})
        self.assertEqual(tool["status"], "completed")
        self.assertEqual(tool["elapsedMs"], 500)

    def test_records_run_error_detail_typo_from_document(self):
        state = V35StreamState(started_at=1.0)
        state.consume(
            {
                "event": {
                    "type": "RUN_ERROR",
                    "code": 500,
                    "detal": "模型服务异常",
                }
            },
            received_at=1.2,
        )

        snapshot = state.snapshot(now=1.2)
        self.assertEqual(snapshot["error"], "模型服务异常")
        self.assertFalse(snapshot["completed"])
        self.assertEqual(snapshot["timing"]["totalMs"], 200)


if __name__ == "__main__":
    unittest.main()
