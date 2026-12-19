(() => {
        const tokenKey = 'khetkosh_access_token';
        const apiBase = window.KHETKOSH_API_BASE || (location.port === '5500' ? `${location.protocol}//${location.hostname}:8000` : location.origin);
        const start = document.getElementById('retellStartCall');
        const end = document.getElementById('retellEndCall');
        const status = document.getElementById('retellCallStatus');
        const error = document.getElementById('retellCallError');
        const language = document.getElementById('retellLanguage');
        if (!start || !end) return;

        let webClient = null;
        let active = false;
        let providerCallId = null;

        function setStatus(text) { if (status) status.textContent = text; }
        function setError(text) { if (!error) return; error.textContent = text || ''; error.hidden = !text; }
        async function api(path, options = {}) {
                const token = sessionStorage.getItem(tokenKey);
                if (!token) throw new Error('Please sign in before starting a voice call.');
                const response = await fetch(new URL(path, apiBase), {
                        ...options,
                        headers: { Authorization: `Bearer ${token}`, ...(options.headers || {}) },
                });
                let data = {};
                try { data = await response.json(); } catch (_) { }
                if (!response.ok) throw new Error(data.detail || `Retell request failed (${response.status}).`);
                return data;
        }

        async function persistCallResult(statusValue, failureReason) {
                if (!providerCallId) return;
                try {
                        await api(`/api/farmer/retell/calls/${encodeURIComponent(providerCallId)}/ended`, {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ status: statusValue, failure_reason: failureReason || '' }),
                        });
                } catch (_) { }
        }

        start.addEventListener('click', async () => {
                if (active) return;
                setError(''); setStatus('Connecting'); start.disabled = true; end.disabled = true;
                try {
                        if (!navigator.mediaDevices?.getUserMedia) {
                                throw new Error('Microphone access requires a supported browser on localhost or HTTPS.');
                        }

                        const micPermission = await navigator.mediaDevices.getUserMedia({ audio: true });
                        micPermission.getTracks().forEach(track => track.stop());

                        const created = await api('/api/farmer/retell/create-call', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ preferred_language: language?.value || 'en' }),
                        });
                        providerCallId = created.call_id;

                        const sdk = window.retellClientJsSdk;
                        if (!sdk?.RetellWebClient) throw new Error('Retell Web SDK did not load. Refresh the page and try again.');
                        webClient = new sdk.RetellWebClient();

                        webClient.on('call_started', () => {
                                active = true; setStatus('Connected'); end.disabled = false;
                        });
                        webClient.on('call_ready', () => setStatus('Listening'));
                        webClient.on('call_ended', () => {
                                active = false; setStatus('Ended'); start.disabled = false; end.disabled = true;
                                persistCallResult('ended');
                                window.dispatchEvent(new CustomEvent('khetkosh:voice-ended'));
                        });
                        webClient.on('error', event => {
                                active = false;
                                const message = typeof event === 'string' ? event : event?.message || 'The voice call failed.';
                                setStatus('Failed'); setError(message); start.disabled = false; end.disabled = true;
                                persistCallResult('failed', message);
                        });

                        await webClient.startCall({
                                callId: created.call_id,
                                accessToken: created.access_token,
                                transport: created.transport,
                                iceServers: created.ice_servers,
                        });
                } catch (err) {
                        active = false; setStatus('Failed');
                        setError(err?.message || 'Unable to connect the voice call.');
                        start.disabled = false; end.disabled = true;
                        persistCallResult('failed', err?.message || 'Unable to connect the voice call.');
                }
        });

        end.addEventListener('click', () => {
                if (!webClient) return;
                setStatus('Ended'); webClient.stopCall();
                active = false; start.disabled = false; end.disabled = true;
                persistCallResult('ended');
        });
})();
