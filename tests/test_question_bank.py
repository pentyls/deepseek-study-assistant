"""Unit tests for the embedded National Security Education question bank."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from study_assistant.capture import encode_image_for_api
from study_assistant.config import AppConfig
from study_assistant.deepseek_client import DeepSeekClient
from study_assistant.question_bank import (
    build_bank_system_prompt,
    load_question_bank,
    search_question_bank,
)


class TestEmbeddedQuestionBank(unittest.TestCase):
    def test_bank_loaded_with_expected_counts_and_complete_answers(self) -> None:
        bank = load_question_bank()
        self.assertIn("国家安全教育", bank.title)
        self.assertEqual(bank.total_count, 534)

        singles = [i for i in bank.items if i.qtype == "单选题"]
        multis = [i for i in bank.items if i.qtype == "多选题"]
        shorts = [i for i in bank.items if i.qtype == "简答题"]
        self.assertEqual(len(singles), 367)
        self.assertEqual(len(multis), 107)
        self.assertEqual(len(shorts), 60)

        # Every objective question must have at least one answer text
        for item in singles:
            self.assertEqual(len(item.answer), 1, f"Single {item.number} bad answer: {item.answer}")
            self.assertEqual(len(item.answer_texts), 1)
        for item in multis:
            self.assertGreaterEqual(len(item.answer), 2, f"Multi {item.number} bad answer: {item.answer}")
            self.assertEqual(len(item.answer_texts), len(item.answer))

    def test_search_matches_known_single_and_multi_questions(self) -> None:
        res1 = search_question_bank("以法律的形式确立了总体国家安全观的指导地位")
        self.assertTrue(res1)
        score1, item1 = res1[0]
        self.assertGreater(score1, 0.85)
        self.assertEqual(item1.answer, "B")
        self.assertEqual(item1.answer_texts, ("《国家安全法》",))

        res2 = search_question_bank("人工智能安全就是要确保人工智能系统的，具有技术和社会双重属性")
        self.assertTrue(res2)
        score2, item2 = res2[0]
        self.assertGreater(score2, 0.85)
        self.assertEqual(item2.answer, "ABD")
        self.assertEqual(item2.answer_texts, ("安全性", "可靠性", "可控性"))

    def test_vision_payload_includes_cached_bank_system_prompt(self) -> None:
        bank_prompt = build_bank_system_prompt()
        self.assertIn("《国家安全教育》题库", bank_prompt)
        self.assertIn("《国家安全法》", bank_prompt)
        self.assertIn("非法金融活动；电信网络诈骗", bank_prompt)

        cfg = AppConfig(api_key="sk-test")
        client = DeepSeekClient(cfg)
        encoded = encode_image_for_api(Image.new("RGB", (64, 64), color=(255, 255, 255)))
        payload = client.build_vision_payload(encoded)
        sys_msg = payload["messages"][0]["content"]
        self.assertIn("--- 内置题库开始 ---", sys_msg)
        self.assertIn("[单5]", sys_msg)
        self.assertIn("[多107]", sys_msg)


if __name__ == "__main__":
    unittest.main()
