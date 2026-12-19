import Vapi from '@vapi-ai/web';

const VAPI_PUBLIC_KEY = '41819b62-db10-40c6-a2f3-fc8ec94d93f9';
const VAPI_ASSISTANT_ID = 'edf5457e-b5ea-4529-9ff9-eae1c4a1f3ee';
const API_BASE = window.KHETKOSH_API_BASE || 'http://127.0.0.1:8000';

const vapi = new Vapi(VAPI_PUBLIC_KEY);

const start = document.getElementById('retellStartCall');
const end = document.getElementById('retellEndCall');
const status = document.getElementById('retellCallStatus');
const substatus = document.getElementById('retellCallSubstatus');
const error = document.getElementById('retellCallError');
const orb = document.getElementById('retellOrb');
const transcript = document.getElementById('retellTranscript');
const language = document.getElementById('retellLanguage');

let internalCallId = null;
let transcriptLines = [];

function setStatus(message, detail = '') {
        if (status) status.textContent = message;
        if (substatus) substatus.textContent = detail;
        if (orb) orb.classList.toggle('is-speaking', message === 'Connected' || message === 'Listening');
}

function setError(message) {
        if (!error) return;
        error.textContent = message || '';
        error.hidden = !message;
}

function appendTranscript(role, text) {
        if (!text) return;
        const clean = String(text).trim();
        if (!clean) return;
        const speaker = role === 'user' ? 'Farmer' : 'Krisha';
        const last = transcriptLines[transcriptLines.length - 1];
        if (last && last.role === role && last.partial) {
                last.text = clean;
        } else {
                transcriptLines.push({ role, text: clean, partial: false });
        }
        if (!transcript) return;
        transcript.querySelector('.voice-empty')?.remove();
        transcript.innerHTML = transcriptLines.map(line => `<p><b>${line.role === 'user' ? 'Farmer' : 'Krisha'}:</b> ${line.text.replace(/[&<>]/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[char]))}</p>`).join('');
        transcript.scrollTop = transcript.scrollHeight;
}

async function api(path, options = {}) {
        const token = sessionStorage.getItem('khetkosh_access_token');
        if (!token) throw new Error('Please sign in before starting a call.');
        const response = await fetch(`${API_BASE}${path}`, {
                ...options,
                headers: { Authorization: `Bearer ${token}`, ...(options.headers || {}) }
        });
        let data = {};
        try { data = await response.json(); } catch (_) { }
        if (!response.ok) throw new Error(data.detail || `Request failed (${response.status}).`);
        return data;
}

async function startBackendCall() {
        return api('/api/farmer/vapi/calls/start', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ preferred_language: language?.value || 'en', assistant_id: VAPI_ASSISTANT_ID })
        });
}

async function endBackendCall(statusValue = 'ended', failureReason = '') {
        if (!internalCallId) return;
        try {
                await api(`/api/farmer/vapi/calls/${encodeURIComponent(internalCallId)}/end`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ status: statusValue, failure_reason: failureReason, transcript: transcriptLines.map(line => ({ role: line.role, text: line.text })) })
                });
        } catch (_) { }
}

vapi.on('call-start', () => {
        setStatus('Connected', 'Krisha is connected. Speak naturally.');
        if (start) start.disabled = true;
        if (end) end.disabled = false;
        setError('');
});

vapi.on('call-end', () => {
        setStatus('Ended', 'Call ended. Saving the conversation history.');
        if (start) start.disabled = false;
        if (end) end.disabled = true;
        endBackendCall('ended');
});

vapi.on('speech-start', () => {
        if (vapi.isMuted && vapi.isMuted()) return;
        setStatus('Listening', 'Krisha is listening…');
});

vapi.on('speech-end', () => setStatus('Connected', 'Krisha is processing your response…'));

vapi.on('message', message => {
        if (message?.type === 'transcript') {
                appendTranscript(message.role, message.transcript);
        } else if (message?.type === 'conversation-update' && Array.isArray(message.conversation)) {
                transcriptLines = [];
                for (const item of message.conversation) {
                        if (item.role && item.content) appendTranscript(item.role, item.content);
                }
        }
});

vapi.on('error', err => {
        console.error('Vapi error:', err);
        setStatus('Failed', 'The call could not connect.');
        setError(err?.message || err?.error?.message || 'Unable to connect to Krisha.');
        if (start) start.disabled = false;
        if (end) end.disabled = true;
        endBackendCall('failed', err?.message || 'Vapi connection error');
});

if (start) {
        start.addEventListener('click', async () => {
                try {
                        setError('');
                        setStatus('Connecting', 'Creating a secure Vapi voice session…');
                        start.disabled = true;
                        transcriptLines = [];
                        if (transcript) transcript.innerHTML = '<p class="voice-empty">Connecting to Krisha…</p>';

                        const callRecord = await startBackendCall();
                        internalCallId = callRecord.call_id;

                        await vapi.start(VAPI_ASSISTANT_ID, {
                                variableValues: {
                                        preferred_language: language?.value || 'en',
                                        khetkosh_call_id: internalCallId
                                }
                        });
                } catch (err) {
                        console.error(err);
                        setStatus('Failed', 'The call could not start.');
                        setError(err?.message || 'Could not start Krisha.');
                        start.disabled = false;
                        if (end) end.disabled = true;
                        endBackendCall('failed', err?.message || 'Could not start Vapi call');
                }
        });
}

if (end) {
        end.addEventListener('click', () => {
                setStatus('Ended', 'Ending the call…');
                vapi.stop();
                endBackendCall('ended');
        });
}
