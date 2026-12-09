import json
import unittest
from unittest.mock import MagicMock, patch

from app.general_assistant import answer_general_question


class GeneralAssistantTests(unittest.TestCase):
    def test_missing_key_keeps_general_ai_disabled(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
            self.assertIsNone(answer_general_question("What is gravity?", []))

    def test_response_text_is_parsed_without_profile_data(self):
        reply = {"output": [{"type": "message", "content": [{"type": "output_text", "text": "Gravity attracts masses."}]}]}
        response = MagicMock()
        response.read.return_value = json.dumps(reply).encode()
        response.__enter__.return_value = response
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key", "OPENAI_MODEL": "test-model"}), \
             patch("app.general_assistant.urlopen", return_value=response) as send:
            answer = answer_general_question("What is gravity?", [])
        self.assertEqual(answer, "Gravity attracts masses.")
        request = send.call_args.args[0]
        body = json.loads(request.data)
        self.assertEqual(body["input"], [{"role": "user", "content": "What is gravity?"}])
        self.assertFalse(body["store"])
