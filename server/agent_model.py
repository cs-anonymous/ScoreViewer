"""The Responses model and event adapter used by every MuseAgent operation."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import HTTPException
from openai import APIConnectionError, APITimeoutError, AsyncOpenAI, OpenAIError
from pydantic_ai import (
    Agent, AgentRunResultEvent, FunctionToolCallEvent, FunctionToolResultEvent,
    OutputToolCallEvent, OutputToolResultEvent, PartDeltaEvent, PartStartEvent,
    TextPart, TextPartDelta, ToolOutput, UsageLimits,
)
from pydantic_ai import exceptions as ai_error
from pydantic_ai.capabilities import CompactionThreshold
from pydantic_ai.messages import CompactionEndEvent, ModelRequest, ModelResponse, UserPromptPart
from pydantic_ai.models.openai import OpenAIResponsesModel as ResponsesModel
from pydantic_ai.providers.openai import OpenAIProvider

from .agent_context import SummarizeContext, compaction_threshold, context_window


LOG = logging.getLogger(__name__)
LLM_CONCURRENCY = 10
llm_slots = asyncio.Semaphore(LLM_CONCURRENCY)


class OpenAIResponsesModel(ResponsesModel):
    on_model_start = None

    async def request(self, messages, model_settings, model_request_parameters):
        async with llm_slots:
            if self.on_model_start:
                self.on_model_start()
            return await super().request(messages, model_settings, model_request_parameters)

    @asynccontextmanager
    async def request_stream(self, messages, model_settings, model_request_parameters, run_context=None):
        async with llm_slots:
            if self.on_model_start:
                self.on_model_start()
            async with super().request_stream(messages, model_settings, model_request_parameters, run_context) as response:
                yield response


TOOL_LABELS = {
    'search_library': 'Search Library metadata',
    'propose_kern': 'Prepare Kern changes',
    'check_kern_rhythm': 'Check Kern rhythm',
    'save_omr_kern': 'Save Kern changes',
    'locate_in_score': 'Locate passages in the score',
    'propose_annotations': 'Prepare annotation groups',
    'read_annotation_targets': 'Read score measures and note positions',
    'read_annotation_groups': 'Read saved annotation groups and colors',
    'stage_annotations': 'Prepare Annotation TSV changes',
    'stage_annotation_tsv': 'Validate and prepare edited Annotation TSV',
    'stage_form_annotations': 'Prepare form annotations',
    'stage_kern': 'Prepare Kern changes',
}


def available():
    return bool(os.getenv('SCOREVIEWER_OMR_AI_MODEL') and
                (os.getenv('SCOREVIEWER_OMR_AI_URL') or os.getenv('SCOREVIEWER_OMR_AI_KEY')))


def open_client(timeout):
    # A local compatible provider may accept requests without authenticating.
    return AsyncOpenAI(
        base_url=os.getenv('SCOREVIEWER_OMR_AI_URL') or 'https://api.openai.com/v1',
        api_key=os.getenv('SCOREVIEWER_OMR_AI_KEY') or 'not-configured',
        max_retries=0, timeout=timeout,
    )


def provider_error(error, vision):
    modality = 'vision' if vision else 'text'
    retry = 'You can resume the review from this page.' if vision else 'You can retry this message.'
    status = getattr(error, 'status_code', None)
    if status in (408, 504, 524):
        return HTTPException(504, f'The model provider timed out (HTTP {status}). {retry}')
    if isinstance(error, (TimeoutError, APITimeoutError, ai_error.ModelTimeoutError, ai_error.RunTimedOut)):
        return HTTPException(504, f'The {modality} model request timed out. {retry}')
    if status == 429:
        if 'DAILY_LIMIT_EXCEEDED' in str(getattr(error, 'body', '')):
            return HTTPException(429, 'The model provider’s daily limit has been reached. Retry after it resets.')
        return HTTPException(429, 'The model provider is busy or has reached its usage limit (HTTP 429).')
    if status in (401, 403):
        return HTTPException(503, f'The model provider denied access (HTTP {status}). Check the API key and model permissions.')
    if isinstance(status, int) and 500 <= status <= 599:
        return HTTPException(503, f'The model provider is temporarily unavailable (HTTP {status}). {retry}')
    if isinstance(error, ai_error.ModelContextWindowExceededError):
        return HTTPException(502, 'The model could not fit this request after context compaction. Try a smaller score range or a shorter request.')
    if isinstance(status, int):
        return HTTPException(502, f'The provider rejected the {modality} Responses request (HTTP {status}).')
    if isinstance(error, (APIConnectionError, ai_error.ModelConnectionError)):
        return HTTPException(503, f'The server could not connect to the model provider. {retry}')
    if isinstance(error, ai_error.OutputTokenLimitExceeded):
        return HTTPException(502, 'The model output was cut short. Use a smaller range or request a shorter answer.')
    if isinstance(error, ai_error.ModelEmptyResponseError):
        return HTTPException(502, f'The provider returned an empty {modality} response. {retry}')
    LOG.warning('Invalid %s Responses result (%s)', modality, type(error).__name__)
    return HTTPException(502, f'The {modality} model output did not match the requested format. {retry}')


async def run_agent(instructions, prompt, history=(), *, output_type=str, output_tool=None,
                    tools=(), vision=False, emit=None, max_tokens=None, retries=2, on_model_start=None,
                    output_validator=None):
    if not available():
        raise HTTPException(503, 'MuseAgent has no model configured.')
    messages = [
        ModelRequest(parts=[UserPromptPart(entry.content)]) if entry.role == 'user'
        else ModelResponse(parts=[TextPart(entry.content)])
        for entry in history
    ]
    timeout = 300 if vision or tools else 120
    try:
        async with open_client(timeout) as client:
            model = OpenAIResponsesModel(
                os.environ['SCOREVIEWER_OMR_AI_MODEL'], provider=OpenAIProvider(openai_client=client),
            )
            if on_model_start:
                model.on_model_start = on_model_start
            output = ToolOutput(output_type, name=output_tool) if output_tool else output_type
            settings = {'openai_store': False, 'timeout': timeout}
            if max_tokens is not None:
                settings['max_tokens'] = max_tokens
            window = context_window.get()
            effective_window = min(window, model.context_window or window)
            agent = Agent(model, instructions=instructions, output_type=output, tools=tools, retries=retries,
                          model_settings=settings, capabilities=[
                              CompactionThreshold(tokens=max(1, compaction_threshold(effective_window))), SummarizeContext(),
                          ])
            if output_validator is not None:
                agent.output_validator(output_validator)
            result = None
            async with agent.run_stream_events(prompt, message_history=messages,
                                               usage_limits=UsageLimits(request_limit=None)) as events:
                async for event in events:
                    if isinstance(event, AgentRunResultEvent):
                        result = event.result
                    elif emit and isinstance(event, CompactionEndEvent):
                        emit('progress', message='Context compacted. Continuing…')
                    elif emit and output_type is str and isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
                        emit('text', text=event.part.content)
                    elif emit and output_type is str and isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
                        emit('text', text=event.delta.content_delta)
                    elif emit and isinstance(event, (OutputToolCallEvent, FunctionToolCallEvent)):
                        emit('tool', label=TOOL_LABELS.get(event.part.tool_name, 'Run score tool'), status='running')
                    elif emit and isinstance(event, (OutputToolResultEvent, FunctionToolResultEvent)):
                        emit('tool', label=TOOL_LABELS.get(event.part.tool_name, 'Run score tool'), status='completed')
            if result is None:
                raise ai_error.UnexpectedModelBehavior('No result received')
            if result.response.finish_reason == 'length':
                raise ai_error.OutputTokenLimitExceeded('Model output reached its token limit')
            return result.output
    except (OpenAIError, ai_error.AgentRunError, TimeoutError, ValueError) as error:
        raise provider_error(error, vision) from error
