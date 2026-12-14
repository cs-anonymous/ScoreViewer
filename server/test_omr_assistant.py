import json
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from openai import AsyncOpenAI
import httpx2 as httpx
from pydantic_ai import ModelRetry, exceptions
from pydantic_ai.messages import CompactionPart, ModelResponse, RetryPromptPart, TextPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from .agent_model import run_agent
from .annotations import score_index
from .omr_assistant import AssistantRequest, LocationReply, propose_kern
from .omr_chat import Context
from .reader_agent import FormMeasureText, NoteText, respond_to_reader
from .test_annotations import CHORD, KERN


class LocationTests(TestCase):
    def test_valid_locations_survive_extra_and_invalid_entries(self):
        reply = LocationReply.model_validate({
            'message': '全曲以 d 小调为主。',
            'locations': [{'line': 0}, *[{'line': n} for n in range(1, 68)]],
        })
        self.assertEqual([point.line for point in reply.locations], list(range(1, 21)))


class MuseAgentModelTests(IsolatedAsyncioTestCase):
    async def test_raw_tsv_tool_keeps_existing_group_identity_with_numbered_headings(self):
        group = {**CHORD, 'number': 7, 'source': 'assistant', 'description': 'Harmony'}
        context = Context('owner', 'score', kern=KERN, saved_kern=KERN, revision='a' * 64,
                          annotation_revision=1, saved_annotations=[group])

        async def model(instructions, prompt, history, *, tools, emit):
            by_name = {tool.__name__: tool for tool in tools}
            response = await by_name['read_annotation_groups'](role='chord', as_tsv=True)
            tsv = response['tsv']
            self.assertIn('[chord-7]\t1\t#7546A3', tsv)
            self.assertIn('\tF/A\t', tsv)
            result = await by_name['stage_annotation_tsv'](tsv.replace('#7546A3', '#008000'))
            self.assertEqual(result['staged_groups'], 1)
            return 'Harmony updated.'

        with patch('server.reader_agent.run_agent', side_effect=model):
            _, artifact = await respond_to_reader(context, KERN, 'Change the harmony color', [], None, None)
        changed, = artifact['annotate']['groups']
        self.assertEqual((changed['id'], changed['number'], changed['color']), (group['id'], 7, '#008000'))

    async def test_form_analysis_only_uses_annotation_tools_when_selected(self):
        index = score_index(KERN)
        context = Context('owner', 'score', kern=KERN, saved_kern=KERN, revision='a' * 64, annotation_revision=0)
        briefs = [
            FormMeasureText(measure=1, text='A(1-4) ①(1-4)开头'),
            FormMeasureText(measure=2, text='Coda(5-8)'),
        ]
        note = NoteText(target='note-L6F2S2', text='高声部', placement='below')
        async def model(instructions, prompt, history, *, tools, emit):
            if tools:
                self.assertEqual([tool.__name__ for tool in tools], ['read_annotation_targets', 'stage_form_annotations'])
                with self.assertRaises(ModelRetry):
                    await tools[1](briefs, [NoteText(target=index['measures'][0], text='Invalid')])
                self.assertEqual((await tools[1](briefs, [note]))['staged_groups'], 2)
            return '曲式分析'
        with patch('server.reader_agent.run_agent', side_effect=model) as run:
            _, artifact = await respond_to_reader(context, KERN, '分析', [], None, None, form=True)
            self.assertIsNone(artifact)
            self.assertEqual(run.call_args.kwargs['tools'], [])
            _, artifact = await respond_to_reader(context, KERN, '标注', [], None, None, form=True, annotate_form=True)
        grouped = artifact['annotate']['groups']
        self.assertEqual([(group['page'], len(group['items'])) for group in grouped], [(1, 2), (2, 1)])
        self.assertEqual(grouped[0]['items'][1]['target'], note.target)
        self.assertEqual(grouped[0]['items'][1]['placement'], 'below')
        self.assertTrue(all(index['targets'][group['items'][0]['target']]['kind'] == 'measure' for group in grouped))

    async def test_score_request_can_exceed_the_old_model_and_tool_limits(self):
        calls = []

        async def read_measure(measure: int):
            calls.append(measure)
            return measure

        async def stream(messages, info):
            if len(calls) < 66:
                measure = len(calls) + 1
                yield {0: DeltaToolCall('read_measure', json.dumps({'measure': measure}))}
            else:
                yield 'All measures read.'

        with (patch('server.agent_model.available', return_value=True),
              patch.dict('os.environ', {'SCOREVIEWER_OMR_AI_MODEL': 'test'}),
              patch('server.agent_model.OpenAIResponsesModel', return_value=FunctionModel(stream_function=stream))):
            result = await run_agent('Read the score.', 'Read measures 1–66.', tools=[read_measure])

        self.assertEqual(calls, list(range(1, 67)))
        self.assertEqual(result, 'All measures read.')

    async def test_compacts_and_retries_a_tool_step_after_context_overflow(self):
        calls = []
        attempts = 0

        async def read_measure(measure: int):
            calls.append(measure)
            return f'Measure {measure}'

        async def summarize(messages, info):
            return ModelResponse(parts=[TextPart('Measure 1 confirmed.')])

        async def stream(messages, info):
            nonlocal attempts
            attempts += 1
            if len(calls) < 2:
                yield {0: DeltaToolCall('read_measure', json.dumps({'measure': len(calls) + 1}))}
                return
            parts = [part for message in messages for part in message.parts]
            if not any(isinstance(part, CompactionPart) for part in parts):
                raise exceptions.ModelContextWindowExceededError('function', 'Provider context overflow')
            self.assertIn('Read measures 1–2.', [part.content for part in parts if isinstance(part, UserPromptPart)])
            self.assertEqual([part.content for part in parts if isinstance(part, ToolReturnPart)], ['Measure 2'])
            yield 'Both measures read.'

        events = []
        with (patch('server.agent_model.available', return_value=True),
              patch.dict('os.environ', {'SCOREVIEWER_OMR_AI_MODEL': 'test'}),
              patch('server.agent_model.OpenAIResponsesModel',
                    return_value=FunctionModel(summarize, stream_function=stream))):
            result = await run_agent('Read the score.', 'Read measures 1–2.', tools=[read_measure],
                                     emit=lambda kind, **data: events.append(kind))

        self.assertEqual(calls, [1, 2])
        self.assertEqual(attempts, 4)
        self.assertIn('progress', events)
        self.assertEqual(result, 'Both measures read.')

    async def test_plain_responses_stream_text_before_the_result(self):
        def event(kind, **data):
            return 'data: ' + json.dumps({'type': kind, **data}) + '\n\n'

        async def provider(request):
            payload = json.loads(request.content)
            self.assertEqual(request.url.path, '/v1/responses')
            self.assertTrue(payload['stream'])
            self.assertFalse(payload['store'])
            self.assertFalse(payload.get('tools'))
            output = {'id': 'msg_test', 'type': 'message', 'role': 'assistant', 'status': 'completed',
                      'content': [{'type': 'output_text', 'text': 'First second', 'annotations': []}]}
            response = {'id': 'resp_test', 'model': 'test', 'created_at': 1, 'status': 'completed',
                        'object': 'response', 'output': [output],
                        'usage': {'input_tokens': 2, 'output_tokens': 3, 'total_tokens': 5}}
            partial = {'item_id': output['id'], 'output_index': 0, 'content_index': 0}
            stream = (
                event('response.created', response={**response, 'output': [], 'status': 'in_progress'}) +
                event('response.output_item.added', output_index=0, item={**output, 'content': [], 'status': 'in_progress'}) +
                event('response.content_part.added', **partial, part={'type': 'output_text', 'text': '', 'annotations': []}) +
                event('response.output_text.delta', **partial, delta='First') +
                event('response.output_text.delta', **partial, delta=' second') +
                event('response.output_item.done', output_index=0, item=output) +
                event('response.completed', response=response)
            )
            return httpx.Response(200, content=stream, headers={'Content-Type': 'text/event-stream'})

        chunks = []
        with patch.dict('os.environ', {'SCOREVIEWER_OMR_AI_MODEL': 'test', 'SCOREVIEWER_OMR_AI_URL': 'https://example.com/v1'}):
            client = AsyncOpenAI(api_key='test', base_url='https://example.com/v1',
                                 http_client=httpx.AsyncClient(transport=httpx.MockTransport(provider)))
            with patch('server.agent_model.open_client', return_value=client):
                result = await run_agent('Answer briefly.', 'Analyze this score.',
                                         emit=lambda kind, **data: chunks.append(data['text']) if kind == 'text' else None)
        self.assertEqual(chunks, ['First', ' second'])
        self.assertEqual(result, 'First second')

    @patch('server.omr_assistant.run_agent', new_callable=AsyncMock)
    async def test_explicit_score_edit_receives_text_annotations(self, model):
        kern = '**kern\n4d\n*-\n'
        group = {'type': 'text', 'page': 1, 'description': '既有批注', 'items': [{'text': '主部'}]}
        await propose_kern(None, 0, kern, AssistantRequest(question='改成降 D', kern=kern), annotations=[group])
        content = model.call_args.args[1]
        self.assertTrue(all(isinstance(part, str) for part in content))
        self.assertIn('4d', content[0])
        self.assertEqual(json.loads(content[1].split('\n', 1)[1]), [group])
        self.assertEqual(model.call_args.kwargs['output_tool'], 'propose_kern')

    async def test_kern_proposal_retries_with_rhythm_diagnostics(self):
        base = '**kern\t**kern\n=7\t=7\n8c\t8e\n8d\t8f\n=\t=\n*-\t*-\n'
        bad = base.replace('8c\t', '16c\t')
        fixed = base.replace('8c\t', '8g\t')
        feedback = []
        calls = 0

        async def stream(messages, info):
            nonlocal calls
            calls += 1
            retries = [part.content for message in messages for part in message.parts
                       if isinstance(part, (RetryPromptPart, ToolReturnPart)) and 'Line 4' in str(part.content)]
            feedback.extend(retries)
            yield {0: DeltaToolCall('propose_kern', json.dumps({
                'message': 'Corrected pitch', 'kern': fixed if retries else bad,
            }), tool_call_id=f'proposal-{calls}')}

        with (patch('server.agent_model.available', return_value=True),
              patch.dict('os.environ', {'SCOREVIEWER_OMR_AI_MODEL': 'test'}),
              patch('server.agent_model.OpenAIResponsesModel', return_value=FunctionModel(stream_function=stream))):
            reply = await propose_kern(None, 0, base, AssistantRequest(question='Correct the pitch.', kern=base))

        self.assertEqual(reply.kern, fixed)
        self.assertEqual(len(feedback), 1)
        self.assertIn('Line 4', feedback[0])
        self.assertIn('Line 5', feedback[0])
        self.assertIn('1/16', feedback[0])
