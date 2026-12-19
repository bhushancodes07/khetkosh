/* KhetKosh real-time browser voice client. Gemini credentials stay on the backend. */
(() => {
        'use strict';
        const $ = id => document.getElementById(id);
        const ui = {
                start: $('voiceStartCall'), end: $('voiceEndCall'), retry: $('voiceRetry'), language: $('voiceLanguage'), consent: $('voiceTranscriptConsent'),
                status: $('voiceStatus'), substatus: $('voiceSubstatus'), connection: $('voiceConnection'), mic: $('voiceMicStatus'), selectedLanguage: $('voiceSelectedLanguage'), speaking: $('voiceSpeakingStatus'),
                duration: $('voiceCallDuration'), error: $('voiceError'), transcript: $('voiceTranscript'), orb: $('voiceOrb'), review: $('voiceReview'), reviewDetails: $('voiceReviewDetails'), save: $('voiceSaveDetails'), edit: $('voiceEditDetails')
        };
        if (!ui.start || !ui.end) return;

        const languageNames = { en: 'English', hi: 'हिन्दी · Hindi', mr: 'मराठी · Marathi' };
        const fieldLabels = { full_name: 'Full name', mobile_number: 'Mobile number', village: 'Village', district: 'District', state: 'State', crop_type: 'Crop', residue_type: 'Residue', quantity: 'Quantity', quantity_unit: 'Unit', availability_period: 'Available', preferred_language: 'Language', contact_consent: 'Follow-up consent' };
        const apiBase = window.KHETKOSH_VOICE_API_BASE || ((location.hostname === 'localhost' || location.hostname === '127.0.0.1') && location.port !== '8000' ? `${location.protocol}//${location.hostname}:8000` : location.origin);
        const state = { sessionId: '', token: '', socket: null, micStream: null, inputContext: null, outputContext: null, processor: null, source: null, active: false, connected: false, startedAt: 0, clock: null, nextAudioAt: 0, pendingDetails: null, saved: false, closing: false, micChunksSent: 0, micRmsSeen: 0, geminiAudioChunks: 0, geminiAudioBytes: 0, speakingInput: false, lastVoiceAt: 0, assistantSpeaking: false };

        function apiUrl(path) { return new URL(path, apiBase).toString(); }
        function websocketUrl(path) { const url = new URL(path, apiBase); url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'; return url.toString(); }
        function setStatus(title, sub = '') { ui.status.textContent = title; ui.substatus.textContent = sub; }
        function setError(message) { ui.error.textContent = message || ''; ui.error.hidden = !message; }
        function setConnected(on) { state.connected = on; ui.connection.textContent = on ? 'Connected' : (state.active ? 'Reconnecting…' : 'Offline'); ui.connection.classList.toggle('is-online', on); }
        function addTranscript(role, text) {
                const empty = ui.transcript.querySelector('.voice-empty'); if (empty) empty.remove();
                const last = ui.transcript.lastElementChild;
                if (last && last.classList.contains('voice-line') && last.classList.contains(role)) {
                        const content = last.querySelector('span');
                        if (content) {
                                const existing = content.textContent.trim();
                                content.textContent = existing && !existing.includes(text) ? `${existing} ${text}` : (text || existing);
                        }
                } else {
                        const item = document.createElement('p'); item.className = `voice-line ${role === 'assistant' ? 'assistant' : 'farmer'}`;
                        const label = document.createElement('b'); label.textContent = role === 'assistant' ? 'Khetkosh Assistant' : 'Farmer';
                        const content = document.createElement('span'); content.textContent = text;
                        item.append(label, content); ui.transcript.appendChild(item);
                }
                ui.transcript.scrollTop = ui.transcript.scrollHeight;
        }
        function renderDetails(details) {
                state.pendingDetails = details;
                ui.reviewDetails.replaceChildren();
                Object.entries(fieldLabels).forEach(([key, label]) => {
                        const value = details[key]; if (value === undefined || value === null || value === '') return;
                        const row = document.createElement('div'); row.className = 'voice-review-item';
                        const term = document.createElement('span'); term.textContent = label;
                        const answer = document.createElement('b'); answer.textContent = key === 'preferred_language' ? (languageNames[value] || value) : key === 'contact_consent' ? (value ? 'Yes' : 'No') : String(value);
                        row.append(term, answer); ui.reviewDetails.appendChild(row);
                });
                ui.review.hidden = false; ui.review.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
        function resampleTo16k(input, inputRate) {
                if (inputRate === 16000) return input;
                const ratio = inputRate / 16000, length = Math.max(1, Math.round(input.length / ratio)), output = new Float32Array(length);
                for (let i = 0; i < length; i++) {
                        const position = i * ratio, before = Math.floor(position), after = Math.min(before + 1, input.length - 1), fraction = position - before;
                        output[i] = input[before] * (1 - fraction) + input[after] * fraction;
                }
                return output;
        }
        function floatToPcm16(floatData) {
                const pcm = new Int16Array(floatData.length);
                for (let i = 0; i < floatData.length; i++) { const value = Math.max(-1, Math.min(1, floatData[i])); pcm[i] = value < 0 ? value * 32768 : value * 32767; }
                return new Uint8Array(pcm.buffer);
        }
        function toBase64(bytes) {
                let binary = ''; const chunk = 0x8000;
                for (let i = 0; i < bytes.length; i += chunk) binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
                return btoa(binary);
        }
        function sendMicAudio(event) {
                if (!state.active || !state.connected || !state.socket || state.socket.readyState !== WebSocket.OPEN) return;
                const channels = event.inputBuffer.numberOfChannels, size = event.inputBuffer.length, mono = new Float32Array(size);
                let sumSquares = 0;
                for (let channel = 0; channel < channels; channel++) {
                        const data = event.inputBuffer.getChannelData(channel);
                        for (let i = 0; i < size; i++) { const value = data[i]; mono[i] += value / channels; sumSquares += value * value; }
                }
                const rms = Math.sqrt(sumSquares / Math.max(1, size * channels));
                const now = performance.now();
                if (state.assistantSpeaking) {
                        return;
                }
                if (rms > 0.012) {
                        state.micRmsSeen++;
                        state.lastVoiceAt = now;
                        if (!state.speakingInput) {
                                state.speakingInput = true;
                                state.socket.send(JSON.stringify({ type: 'vad_start' }));
                                diag('microphone speech start', { rms });
                        }
                } else if (state.speakingInput && now - (state.lastVoiceAt || 0) > 700) {
                        state.speakingInput = false;
                        state.socket.send(JSON.stringify({ type: 'vad_end' }));
                        diag('microphone speech end', { rms });
                }
                const pcm = floatToPcm16(resampleTo16k(mono, state.inputContext.sampleRate));
                state.socket.send(JSON.stringify({ type: 'audio', data: toBase64(pcm) }));
                state.micChunksSent++;
                if (state.micChunksSent === 1 || state.micChunksSent % 100 === 0) {
                        diag('microphone chunk sent', { count: state.micChunksSent, pcmBytes: pcm.length, inputRate: state.inputContext.sampleRate, rmsAboveThreshold: state.micRmsSeen });
                }
        }
        async function prepareAudio() {
                state.micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1, sampleRate: 16000 }, video: false });
                const tracks = state.micStream.getTracks().map(track => ({ kind: track.kind, enabled: track.enabled, muted: track.muted, readyState: track.readyState }));
                diag('microphone permission granted', { tracks });
                ui.mic.textContent = 'Microphone on'; ui.mic.classList.add('is-online');
                const AudioContextClass = window.AudioContext || window.webkitAudioContext;
                if (!AudioContextClass) throw new Error('This browser does not support Web Audio. Try an up-to-date Chrome, Edge, or Firefox.');
                state.inputContext = new AudioContextClass({ sampleRate: 16000 }); state.outputContext = new AudioContextClass({ sampleRate: 24000 });
                await Promise.all([state.inputContext.resume(), state.outputContext.resume()]);
                diag('AudioContexts resumed', { inputState: state.inputContext.state, outputState: state.outputContext.state, inputRate: state.inputContext.sampleRate });
                state.micStream.getAudioTracks().forEach(track => {
                        track.addEventListener('ended', () => {
                                if (state.active) {
                                        diag('microphone track ended unexpectedly', { readyState: track.readyState });
                                        setError('Microphone track ended. End and restart the call.');
                                }
                        });
                        track.addEventListener('mute', () => { if (state.active) diag('microphone track muted', {}); });
                        track.addEventListener('unmute', () => { if (state.active) diag('microphone track unmuted', {}); });
                });
                state.source = state.inputContext.createMediaStreamSource(state.micStream);
                state.processor = state.inputContext.createScriptProcessor(4096, 1, 1);
                state.processor.onaudioprocess = sendMicAudio;
                const mute = state.inputContext.createGain(); mute.gain.value = 0;
                state.source.connect(state.processor); state.processor.connect(mute); mute.connect(state.inputContext.destination);
                clearInterval(state.captureWatch);
                state.captureWatch = setInterval(() => {
                        if (!state.active) return;
                        const track = state.micStream?.getAudioTracks()[0];
                        diag('continuous capture heartbeat', { chunksSent: state.micChunksSent, trackState: track?.readyState, trackEnabled: track?.enabled, trackMuted: track?.muted, socketReadyState: state.socket?.readyState });
                }, 5000);
                diag('continuous capture pipeline started', {});
        }
        async function playPcm(base64) {
                state.assistantSpeaking = true;
                if (!state.outputContext) { diag('playback skipped', { reason: 'output context unavailable' }); return; }
                if (state.outputContext.state !== 'running') {
                        try { await state.outputContext.resume(); } catch (error) { diag('playback resume failed', { message: error.message }); }
                }
                const raw = atob(base64), samples = new Int16Array(raw.length / 2);
                for (let i = 0; i < samples.length; i++) samples[i] = (raw.charCodeAt(i * 2) & 255) | (raw.charCodeAt(i * 2 + 1) << 8);
                const buffer = state.outputContext.createBuffer(1, samples.length, 24000), channel = buffer.getChannelData(0);
                for (let i = 0; i < samples.length; i++) channel[i] = samples[i] / 32768;
                const source = state.outputContext.createBufferSource(); source.buffer = buffer; source.connect(state.outputContext.destination);
                const when = Math.max(state.outputContext.currentTime + 0.02, state.nextAudioAt); source.start(when); state.nextAudioAt = when + buffer.duration;
                state.geminiAudioChunks++; state.geminiAudioBytes += raw.length;
                if (state.geminiAudioChunks === 1 || state.geminiAudioChunks % 25 === 0) {
                        diag('browser decoded and scheduled audio', { chunkCount: state.geminiAudioChunks, chunkBytes: raw.length, totalBytes: state.geminiAudioBytes, outputState: state.outputContext.state, outputRate: 24000 });
                }
                ui.speaking.textContent = 'Speaking'; ui.orb.classList.add('is-speaking');
                source.onended = () => { if (state.outputContext && state.outputContext.currentTime >= state.nextAudioAt - 0.05) { ui.speaking.textContent = state.connected ? 'Listening' : 'Waiting'; ui.orb.classList.remove('is-speaking'); } };
        }
        async function request(path, options = {}) {
                const response = await fetch(apiUrl(path), options); let data = {};
                try { data = await response.json(); } catch (_) { /* non-JSON backend response */ }
                if (!response.ok) throw new Error(data.detail || `Request failed (${response.status}).`);
                return data;
        }
        function startClock() {
                state.startedAt = Date.now(); clearInterval(state.clock);
                state.clock = setInterval(() => { const seconds = Math.floor((Date.now() - state.startedAt) / 1000); ui.duration.textContent = `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`; }, 500);
        }
        function stopMedia() {
                clearInterval(state.captureWatch); state.captureWatch = null;
                if (state.processor) { state.processor.disconnect(); state.processor.onaudioprocess = null; state.processor = null; }
                if (state.source) { state.source.disconnect(); state.source = null; }
                if (state.micStream) { state.micStream.getTracks().forEach(track => track.stop()); state.micStream = null; }
                [state.inputContext, state.outputContext].forEach(context => { if (context && context.state !== 'closed') context.close().catch(() => { }); });
                state.inputContext = state.outputContext = null;
                ui.mic.textContent = 'Microphone off'; ui.mic.classList.remove('is-online'); ui.speaking.textContent = 'Waiting'; ui.orb.classList.remove('is-speaking');
        }
        function onSocketMessage(event) {
                let message; try { message = JSON.parse(event.data); } catch (_) { diag('invalid WebSocket message', { bytes: event.data?.length }); return; }
                if (message.type === 'status') {
                        diag('WebSocket status', { status: message.status });
                        setConnected(message.status === 'connected'); setStatus(message.status === 'connected' ? 'Connected — say hello' : 'Connecting to the AI…', message.message || '');
                        if (message.status === 'connected') { state.socket.send(JSON.stringify({ type: 'start' })); diag('sent Gemini start trigger', {}); }
                }
                else if (message.type === 'audio') { diag('browser received Gemini audio', { base64Bytes: message.data?.length || 0 }); playPcm(message.data).catch(error => diag('audio playback error', { message: error.message })); }
                else if (message.type === 'transcript') { diag('browser received transcript', { role: message.role, characterCount: message.text?.length || 0 }); addTranscript(message.role, message.text); }
                else if (message.type === 'language') { ui.selectedLanguage.textContent = languageNames[message.language] || 'Not selected'; diag('language selected', { language: message.language }); }
                else if (message.type === 'turn_complete') { state.assistantSpeaking = false; state.speakingInput = false; diag('Gemini turn complete', {}); if (!state.outputContext || state.outputContext.currentTime >= state.nextAudioAt - 0.05) { ui.speaking.textContent = 'Listening'; ui.orb.classList.remove('is-speaking'); } }
                else if (message.type === 'review') renderDetails(message.details);
                else if (message.type === 'error') { diag('voice backend error', { message: message.message }); setError(message.message || 'The voice connection encountered an error.'); }
                else if (message.type === 'pong') return;
        }
        function diag(stage, details) { console.info('[KhetKosh audio]', stage, details || {}); }
        async function startCall() {
                if (state.active) return;
                setError(''); ui.review.hidden = true; state.pendingDetails = null; state.saved = false;
                ui.transcript.replaceChildren(); setStatus('Requesting microphone permission…', 'Allow microphone access in your browser to continue.'); ui.mic.textContent = 'Requesting…';
                ui.start.disabled = true;
                try {
                        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new Error('Microphone access requires HTTPS or localhost in a supported browser.');
                        await prepareAudio();
                        setStatus('Starting secure voice session…', 'Connecting to Khetkosh voice service.');
                        const session = await request('/api/voice/sessions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ language: ui.language.value, transcript_consent: ui.consent.checked }) });
                        state.sessionId = session.session_id; state.token = session.session_token; state.active = true; state.closing = false;
                        ui.selectedLanguage.textContent = 'Awaiting choice'; ui.start.disabled = true; ui.end.disabled = false; ui.retry.hidden = true;
                        state.socket = new WebSocket(websocketUrl(session.websocket_path));
                        state.socket.onopen = () => { diag('browser WebSocket open', { path: session.websocket_path }); state.socket.send(JSON.stringify({ type: 'auth', token: state.token })); diag('browser sent session authentication', {}); };
                        state.socket.onmessage = onSocketMessage;
                        state.socket.onerror = () => { diag('browser WebSocket error', { readyState: state.socket.readyState }); setError('Live connection failed. Check your internet connection and backend status.'); };
                        state.socket.onclose = (event) => {
                                diag('browser WebSocket closed', { code: event.code, clean: event.wasClean });
                                setConnected(false);
                                if (state.active && !state.closing) { setStatus('Connection lost', 'End this call and start a fresh session to reconnect.'); ui.retry.hidden = false; }
                        };
                        startClock();
                } catch (error) {
                        stopMedia(); state.active = false; ui.start.disabled = false; ui.end.disabled = true;
                        setStatus('Could not start call', 'Check microphone permission and backend configuration, then retry.'); setError(error.message);
                }
        }
        async function endCall() {
                if (!state.active) return;
                state.closing = true; const id = state.sessionId, token = state.token;
                state.active = false; clearInterval(state.clock); ui.end.disabled = true; ui.start.disabled = false; ui.retry.hidden = true;
                if (state.socket && state.socket.readyState === WebSocket.OPEN) { try { state.socket.send(JSON.stringify({ type: 'end' })); } catch (_) { /* connection already gone */ } state.socket.close(); }
                state.socket = null; stopMedia(); setConnected(false); setStatus('Call ended', state.saved ? 'Confirmed details were saved.' : 'Unconfirmed details were not saved.');
                try { await request(`/api/voice/sessions/${encodeURIComponent(id)}/end`, { method: 'POST', headers: { Authorization: `Bearer ${token}` } }); }
                catch (error) { setError(`Call audio ended, but call metadata could not be finalized: ${error.message}`); }
                state.sessionId = ''; state.token = ''; state.closing = false;
        }
        async function saveDetails() {
                if (!state.pendingDetails || !state.sessionId || !state.active) return;
                ui.save.disabled = true; setError('');
                try {
                        await request(`/api/voice/sessions/${encodeURIComponent(state.sessionId)}/confirmed`, { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${state.token}` }, body: JSON.stringify({ confirmed: true, details: state.pendingDetails }) });
                        state.saved = true; state.pendingDetails = null; ui.review.hidden = true; setStatus('Details saved securely', 'The farmer confirmed the summary. Continue the conversation or end the call.');
                        if (state.socket && state.socket.readyState === WebSocket.OPEN) state.socket.send(JSON.stringify({ type: 'saved' }));
                } catch (error) { setError(`Details were not saved: ${error.message} Keep this page open and retry.`); }
                finally { ui.save.disabled = false; }
        }
        ui.start.addEventListener('click', startCall);
        ui.end.addEventListener('click', endCall);
        ui.retry.addEventListener('click', () => { endCall().finally(() => { ui.retry.hidden = true; startCall(); }); });
        ui.save.addEventListener('click', saveDetails);
        ui.edit.addEventListener('click', () => { ui.review.hidden = true; state.pendingDetails = null; setStatus('Please correct the details by voice', 'The assistant will ask questions and read back the updated summary.'); if (state.socket && state.socket.readyState === WebSocket.OPEN) state.socket.send(JSON.stringify({ type: 'correction' })); });
        window.addEventListener('pagehide', () => { if (state.socket) state.socket.close(); stopMedia(); });
})();
