from __future__ import annotations

import os
from typing import Any

from google import genai
from google.genai import types

from .conversation import SYSTEM_INSTRUCTION

LIVE_MODEL = os.getenv("GEMINI_LIVE_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025")


def create_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured on the backend.")
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))


def live_config() -> types.LiveConnectConfig:
    farmer_parameters = types.Schema(
        type="OBJECT",
        properties={
            "full_name": types.Schema(type="STRING"),
            "mobile_number": types.Schema(type="STRING", description="Only voluntarily provided mobile number; otherwise empty string."),
            "village": types.Schema(type="STRING"),
            "district": types.Schema(type="STRING"),
            "state": types.Schema(type="STRING"),
            "crop_type": types.Schema(type="STRING"),
            "residue_type": types.Schema(type="STRING"),
            "quantity": types.Schema(type="NUMBER"),
            "quantity_unit": types.Schema(type="STRING", enum=["kg", "quintal", "tonne"]),
            "availability_period": types.Schema(type="STRING"),
            "preferred_language": types.Schema(type="STRING", enum=["hi", "mr", "en"]),
            "contact_consent": types.Schema(type="BOOLEAN", description="The caller explicitly consented to save the details and use a voluntarily provided number for follow-up."),
        },
        required=["full_name", "village", "district", "state", "crop_type", "residue_type", "quantity", "quantity_unit", "availability_period", "preferred_language", "contact_consent"],
    )
    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                disabled=False,
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                prefix_padding_ms=300,
                silence_duration_ms=700,
            )
        ),
        system_instruction=types.Content(parts=[types.Part(text=SYSTEM_INSTRUCTION)]),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Kore")),
        ),
        tools=[types.Tool(function_declarations=[
            types.FunctionDeclaration(
                name="present_farmer_summary",
                description="Browser demo only: show a review card after all fields are collected, read back, and farmer explicitly confirms. This tool does not save. Do not call if consent is missing.",
                parameters=farmer_parameters,
            ),
            types.FunctionDeclaration(
                name="submit_confirmed_farmer_details",
                description="Telephone calls only: persist details after all required fields were read back, the caller explicitly confirmed the summary, and they consented to saving/contact. The backend saves immediately; report success only if the result says saved.",
                parameters=farmer_parameters,
            ),
            types.FunctionDeclaration(
                name="set_transcript_consent",
                description="Telephone only: after explicitly asking whether the caller consents to retaining a text transcript, set that exact choice. Call with false if the caller declines. Audio is never stored.",
                parameters=types.Schema(type="OBJECT", properties={"consent": types.Schema(type="BOOLEAN")}, required=["consent"]),
            ),
            types.FunctionDeclaration(
                name="set_preferred_language",
                description="After the farmer selects Hindi, Marathi, or English, report the selected language to the app. Do not guess or call before they choose.",
                parameters=types.Schema(type="OBJECT", properties={"language": types.Schema(type="STRING", enum=["hi", "mr", "en"])}, required=["language"]),
            ),
        ])],
    )


def tool_response(call_id: str | None, result: dict[str, Any], name: str = "present_farmer_summary") -> types.LiveClientToolResponse:
    return types.LiveClientToolResponse(function_responses=[
        types.FunctionResponse(id=call_id, name=name, response=result)
    ])
