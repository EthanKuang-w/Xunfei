import unittest

from xunfei_playground.response_parser import StreamState


class ResponseParserTests(unittest.TestCase):
    def test_consumes_processing_and_final_frames(self):
        state = StreamState()
        state.consume(
            {
                "header": {"code": 3002, "message": "AI处理中"},
                "questionId": "question-1",
                "userId": "user-1",
            }
        )
        self.assertFalse(state.completed)
        self.assertEqual(state.question_id, "question-1")

        state.consume(
            {
                "header": {"code": 1, "message": "正常消息返回"},
                "data": {
                    "answers": [
                        {
                            "seq": 2,
                            "status": 2,
                            "originalText": "恶心。",
                            "text": "头疼，并且伴有恶心。",
                            "reasoningText": "需要进一步询问危险信号。",
                        }
                    ]
                },
            }
        )
        self.assertTrue(state.completed)
        self.assertEqual(state.answer, "头疼，并且伴有恶心。")
        self.assertEqual(state.reasoning, "需要进一步询问危险信号。")
        self.assertEqual(len(state.frames), 2)

    def test_falls_back_to_incremental_text(self):
        state = StreamState()
        state.consume(
            {"header": {"code": 1}, "data": {"answers": [{"originalText": "第一"}]}}
        )
        state.consume(
            {"header": {"code": 1}, "data": {"answers": [{"originalText": "第二"}]}}
        )
        self.assertEqual(state.answer, "第一第二")


if __name__ == "__main__":
    unittest.main()
