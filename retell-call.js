import { RetellWebClient } from './node_modules/retell-client-js-sdk/dist/index.modern.mjs';

(() => {
        'use strict';
        const start = document.getElementById('retellStartCall');
        const end = document.getElementById('retellEndCall');
        const status = document.getElementById('retellCallStatus');
        const error = document.getElementById('retellCallError');
        const substatus = document.getElementById('retellCallSubstatus');
        const orb = document.getElementById('retellOrb');
        const language = document.getElementById('retellLanguage');
        if (!start || !end) return;

        const apiBase = window.KHETKOSH_API_BASE || 'http://127.0.0.1:8000';
        let client = null;
        let providerCallId = null;
        let active = false;
        let connectionTimer = null;

        function setStatus(value) {
                if (status) status.textContent = value;
                if (substatus) {
                        substatus.textContent = value === 'Connected' ? 'Krisha is connected. Speak naturally.' :
                                value === 'Listening' ? 'Listening to the farmer…' :
                                        value === 'Connecting' ? 'Creating a secure Retell WebRTC session…' :
                                                value === 'Failed' ? 'The call could not connect.' :
                                                        value === 'Ended' ? 'Call ended. Conversation history is being saved.' : 'Sign in and start a continuous two-way call.';
                }
                if (orb) orb.classList.toggle('is-speaking', value === 'Connected' || value === 'Listening');
        }
        function setError(value) { if (!error) return; error.textContent = value || ''; error.hidden = !value; }
        async function api(path, options = {}) {
                const token = sessionStorage.getItem('khetkosh_access_token');
                if (!token) throw new Error('Please sign in before starting a call.');
                const response = await fetch(`${apiBase}${path}`, { ...options, headers: { Authorization: `Bearer ${token}`, ...(options.headers || {}) } });
                let data = {};
                try { data = await response.json(); } catch (_) { }
                if (!response.ok) throw new Error(data.detail || `Retell request failed (${response.status}).`);
                return data;
        }
        async function persist(statusValue, failureReason = '') {
                if (!providerCallId) return;
                try { await api(`/api/farmer/retell/calls/${encodeURIComponent(providerCallId)}/ended`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status: statusValue, failure_reason: failureReason }) }); } catch (_) { }
        }

        function clearConnectionTimer() { if (connectionTimer) { clearTimeout(connectionTimer); connectionTimer = null; } }

        start.addEventListener('click', async () => {
                if (active) return;
                setError(''); setStatus('Connecting'); start.disabled = true;
                try {
                        const created = await api('/api/farmer/retell/create-call', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ preferred_language: language?.value || 'en' }) });
                        providerCallId = created.call_id;

                        client = new RetellWebClient();
                        client.on('call_started', () => { clearConnectionTimer(); active = true; setStatus('Connected'); end.disabled = false; });
                        client.on('call_ready', () => { clearConnectionTimer(); setStatus('Listening'); });
                        client.on('call_ended', () => { clearConnectionTimer(); active = false; setStatus('Ended'); start.disabled = false; end.disabled = true; persist('ended'); });
                        client.on('error', event => {
                                clearConnectionTimer();
                                const message = typeof event === 'string' ? event : event?.message || 'Call connection failed.';
                                active = false; setStatus('Failed'); setError(message); start.disabled = false; end.disabled = true; persist('failed', message);
                        });
                        connectionTimer = setTimeout(() => {
                                if (!active) {
                                        setStatus('Failed'); setError('Call did not connect within 20 seconds. Check microphone permission, internet/TURN access, and browser WebRTC support.');
                                        start.disabled = false; end.disabled = true;
                                        if (client) client.stopCall();
                                        persist('failed', 'Retell WebRTC connection timeout');
                                }
                        }, 20000);
                        await client.startCall({ callId: created.call_id, accessToken: created.access_token, transport: created.transport, iceServers: created.ice_servers });
                } catch (err) {
                        clearConnectionTimer();
                        active = false; setStatus('Failed'); setError(err.message || 'Unable to connect.'); start.disabled = false; end.disabled = true; persist('failed', err.message || 'Unable to connect.');
                }
        });

        end.addEventListener('click', () => {
                if (!client) return;
                clearConnectionTimer();
                client.stopCall(); active = false; setStatus('Ended'); start.disabled = false; end.disabled = true; persist('ended');
        });
})();
