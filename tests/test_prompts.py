import unittest

from xunfei_playground.errors import PlaygroundError
from xunfei_playground.prompts import (
    APP_PROMPT_PRESETS,
    GENERAL_PROMPT,
    GENERAL_ONLY_PROMPT,
    SPECIALTY_TRIAGE_PROMPT,
    USER_SYMPTOM_PLACEHOLDER,
    compose_prompt,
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
            result.startswith("【本次用戶輸入】\n我头疼两天，还有点恶心")
        )
        self.assertNotIn(USER_SYMPTOM_PLACEHOLDER, result)
        self.assertIn("【曉醫共用規則】", result)
        self.assertIn("【目前模組：專科建議】", result)
        self.assertIn("明顯粵語口語輸入", result)
        self.assertIn("按句子的主要語法及表達方式", result)
        self.assertIn("【藥物名稱格式】", result)
        self.assertIn("Paracetamol（撲熱息痛）", result)
        self.assertIn("建議方向：", result)

    def test_each_preset_combines_general_with_only_its_module(self):
        headings = {
            "symptom": "【目前模組：症狀諮詢】",
            "report": "【目前模組：報告解讀】",
            "medication": "【目前模組：用藥諮詢】",
            "specialty": "【目前模組：專科建議】",
        }
        for preset in APP_PROMPT_PRESETS:
            with self.subTest(preset=preset["id"]):
                self.assertEqual(preset["generalPrompt"], GENERAL_PROMPT)
                self.assertEqual(
                    preset["promptTemplate"],
                    compose_prompt(preset["modulePrompt"]),
                )
                self.assertIn(headings[preset["id"]], preset["promptTemplate"])
                for other_id, heading in headings.items():
                    if other_id != preset["id"]:
                        self.assertNotIn(heading, preset["promptTemplate"])

    def test_general_only_prompt_supports_unselected_mode(self):
        result = render_prompt_template(
            GENERAL_ONLY_PROMPT,
            "我今日有少少頭痛",
        )
        self.assertIn("【曉醫共用規則】", result)
        self.assertIn("【目前模式：一般健康諮詢】", result)
        self.assertIn("【專科名稱】", result)
        self.assertIn("家庭醫學／普通科、腸胃肝臟科", result)
        self.assertIn("Family Medicine, Gastroenterology", result)
        self.assertIn("NSAIDs（非類固醇消炎止痛藥）", result)
        self.assertIn("兒童發燒並同時出現異常嗜睡", result)
        self.assertIn("胸口緊、胸悶或 chest tightness", result)
        self.assertIn("【一般症狀回答最低內容】", result)
        self.assertIn("可能相關方向、可安全採取的日常護理", result)
        self.assertIn("我今日有少少頭痛", result)
        self.assertNotIn("【目前模組：", result)

    def test_symptom_prompt_prioritises_risk_without_length_limit(self):
        symptom = next(
            item for item in APP_PROMPT_PRESETS if item["id"] == "symptom"
        )["modulePrompt"]
        self.assertIn("先識別是否存在危險訊號", symptom)
        self.assertIn("需要補充：（資料足夠時可省略）", symptom)
        self.assertIn("必須結合本輪與之前相關症狀", symptom)
        self.assertNotIn("輕微症狀保持簡短", symptom)
        self.assertNotIn("字數", symptom)

    def test_report_prompt_preserves_terms_and_routes_report_types(self):
        report_preset = next(
            item for item in APP_PROMPT_PRESETS if item["id"] == "report"
        )
        self.assertEqual(
            report_preset["inputScene"],
            "healthExaminationReportExplain",
        )
        report = report_preset["modulePrompt"]
        self.assertIn("沒有醫學背景的用戶", report)
        self.assertIn("必須保留報告中的專業術語", report)
        self.assertIn("心電圖（ECG）", report)
        self.assertIn("CT、MRI、X-ray或超聲波", report)
        self.assertIn("病理、細胞或其他專科報告", report)
        self.assertIn("不得把自動判讀當成確診", report)
        self.assertIn("不得猜測或自行修正", report)
        self.assertIn("解釋不設長度限制", report)

    def test_medication_prompt_checks_identity_interactions_and_profile(self):
        medication = next(
            item for item in APP_PROMPT_PRESETS if item["id"] == "medication"
        )["modulePrompt"]
        self.assertIn("先確認英文通用名、有效成分、劑型及強度", medication)
        self.assertIn("不得猜測有效成分", medication)
        self.assertIn("藥物與藥物、酒精、食物、保健品", medication)
        self.assertIn("藥物過敏、其他過敏、肝腎疾病", medication)
        self.assertIn("懷疑服藥過量", medication)
        self.assertIn("回覆不設長度限制", medication)

    def test_specialty_prompt_prioritises_emergency_and_hk_terms(self):
        specialty = next(
            item for item in APP_PROMPT_PRESETS if item["id"] == "specialty"
        )["modulePrompt"]
        self.assertIn("香港用戶容易理解的名稱", specialty)
        self.assertIn("骨科", specialty)
        self.assertIn("急症室優先於門診專科", specialty)
        self.assertIn("同時涉及身體和情緒症狀", specialty)
        self.assertIn("主要建議方向：", specialty)
        self.assertIn("回覆不設長度限制", specialty)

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
