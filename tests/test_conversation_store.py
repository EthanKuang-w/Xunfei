import os
import tempfile
import unittest

from xunfei_playground.conversation_store import (
    append_exchange,
    clear_conversation,
    get_history,
    list_conversations,
    reset_conversations,
)


class ConversationStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        os.environ["XUNFEI_CONVERSATION_DB"] = os.path.join(
            self.temp_directory.name,
            "conversations.sqlite3",
        )

    def tearDown(self):
        reset_conversations()
        os.environ.pop("XUNFEI_CONVERSATION_DB", None)
        self.temp_directory.cleanup()

    def test_history_is_isolated_by_uid_and_chat_id(self):
        append_exchange("user-a", "chat-1", "question a", "answer a")
        append_exchange("user-b", "chat-1", "question b", "answer b")

        self.assertEqual(get_history("user-a", "chat-1")[0]["content"], "question a")
        self.assertEqual(get_history("user-b", "chat-1")[0]["content"], "question b")

    def test_history_limit_keeps_most_recent_messages(self):
        for index in range(12):
            append_exchange("user", "chat", f"q{index}", f"a{index}")

        history = get_history("user", "chat")
        self.assertEqual(len(history), 20)
        self.assertEqual(history[0]["content"], "q2")
        self.assertEqual(history[-1]["content"], "a11")

    def test_clear_returns_removed_message_count(self):
        append_exchange("user", "chat", "question", "answer")
        self.assertEqual(clear_conversation("user", "chat"), 2)
        self.assertEqual(get_history("user", "chat"), [])

    def test_list_conversations_uses_first_question_as_title_and_latest_first(self):
        append_exchange("user", "older", "First question in older chat", "answer")
        append_exchange("user", "newer", "Latest conversation question", "answer")
        append_exchange("other-user", "hidden", "Do not expose this", "answer")

        conversations = list_conversations("user")

        self.assertEqual([item["chatId"] for item in conversations], ["newer", "older"])
        self.assertEqual(conversations[0]["title"], "Latest conversation question")
        self.assertEqual(conversations[0]["messageCount"], 2)


if __name__ == "__main__":
    unittest.main()
