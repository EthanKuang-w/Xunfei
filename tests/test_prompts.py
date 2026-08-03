import unittest

from xunfei_playground.errors import PlaygroundError
from xunfei_playground.prompts import (
    SPECIALTY_TRIAGE_PROMPT,
    USER_SYMPTOM_PLACEHOLDER,
    render_prompt_template,
)


class PromptTests(unittest.TestCase):
    def test_replaces_user_symptom_placeholder(self):
        result = render_prompt_template(
            SPECIALTY_TRIAGE_PROMPT,
            "我头疼两天，还有点恶心",
        )
        self.assertIn("我头疼两天，还有点恶心", result)
        self.assertTrue(
            result.startswith("【本次用户输入】\n我头疼两天，还有点恶心")
        )
        self.assertNotIn(USER_SYMPTOM_PLACEHOLDER, result)
        self.assertIn("【严格禁止事项】", result)
        self.assertIn("【回答原则】", result)
        self.assertIn("【推荐回复结构】", result)
        self.assertIn("信息不足时写明", result)
        self.assertIn("普通问题建议控制在约100-180个中文字", result)

    def test_requires_placeholder(self):
        with self.assertRaisesRegex(PlaygroundError, "must contain"):
            render_prompt_template("No placeholder here", "headache")

    def test_replaces_report_and_health_profile_placeholders(self):
        result = render_prompt_template(
            (
                "Question: {user_input}\n"
                "OCR: {report_ocr_content}\n"
                "Profile: {user_health_profile}"
            ),
            "Please explain this report",
            report_ocr_content="ALT 80 U/L (high)",
            user_health_profile="Penicillin allergy",
        )
        self.assertIn("Please explain this report", result)
        self.assertIn("ALT 80 U/L (high)", result)
        self.assertIn("Penicillin allergy", result)
        self.assertNotIn("{report_ocr_content}", result)


if __name__ == "__main__":
    unittest.main()
