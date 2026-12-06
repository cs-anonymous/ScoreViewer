import json
from email.message import Message
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException

from .omr_assistant import AssistantReply, AssistantRequest, proofread, request_reply


def completion(message):
    response = BytesIO(json.dumps({
        'choices': [{'message': {'content': json.dumps(message)}, 'finish_reason': 'stop'}],
    }).encode())
    response.headers = Message()
    response.headers['Content-Type'] = 'application/json'
    return response


class ScoreChatReplyTests(TestCase):
    @patch.dict('os.environ', {'SCOREVIEWER_OMR_AI_MODEL': 'test', 'SCOREVIEWER_OMR_AI_URL': 'https://example.com'})
    def test_form_analysis_survives_excess_locations_and_receives_annotations_as_text(self):
        message = '全曲以 d 小调为主。'
        response = completion({'message': message, 'kern': None,
                               'locations': [{'line': 0}, *[{'line': n} for n in range(1, 68)]]})
        kern = '**kern\n4d\n*-\n'
        group = {'type': 'text', 'page': 1, 'description': '既有批注', 'items': [{'text': '主部'}]}
        with patch('server.omr_assistant.urlopen', return_value=response) as send:
            reply = proofread(None, 0, kern, AssistantRequest(question='请分析曲式', kern=kern),
                              annotations=[group])
        self.assertEqual(reply.message, message)
        self.assertIsNone(reply.kern)
        self.assertEqual([point.line for point in reply.locations], list(range(1, 21)))
        provider_request = json.loads(send.call_args.args[0].data)
        content = provider_request['messages'][-1]['content']
        self.assertTrue(all(part['type'] == 'text' for part in content))
        self.assertIn('2| 4d', content[0]['text'])
        self.assertEqual(json.loads(content[1]['text'].split('\n', 1)[1]), [group])

    @patch.dict('os.environ', {'SCOREVIEWER_OMR_AI_MODEL': 'test', 'SCOREVIEWER_OMR_AI_URL': 'https://example.com'})
    def test_schema_error_identifies_the_request_modality(self):
        for vision in (False, True):
            with self.subTest(vision=vision), patch('server.omr_assistant.urlopen', return_value=completion({})):
                with self.assertLogs('server.omr_assistant', level='WARNING'):
                    with self.assertRaises(HTTPException) as error:
                        request_reply('system', 'request', [], AssistantReply, vision)
                self.assertEqual(error.exception.status_code, 502)
                self.assertIn('vision' if vision else 'text', error.exception.detail)
