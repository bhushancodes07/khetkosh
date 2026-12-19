(() => {
        'use strict';
        const tokenKey = 'khetkosh_access_token';
        const apiBase = window.KHETKOSH_API_BASE || (location.port === '5500' ? `${location.protocol}//${location.hostname}:8000` : location.origin);
        const workspace = document.getElementById('workspace');
        const tabs = document.getElementById('wsTabs');
        const body = document.getElementById('wsBody');
        const refresh = document.getElementById('wsRefresh');
        const logout = document.getElementById('wsLogoutBtn');
        if (!workspace || !tabs || !body) return;

        let profile = null;
        let activeTab = 'profile';

        async function api(path, options = {}) {
                const token = sessionStorage.getItem(tokenKey);
                if (!token) throw new Error('Please sign in.');
                const response = await fetch(new URL(path, apiBase), { ...options, headers: { Authorization: `Bearer ${token}`, ...(options.headers || {}) } });
                let data = {};
                try { data = await response.json(); } catch (_) { }
                if (!response.ok) throw new Error(data.detail || `Request failed (${response.status}).`);
                return data;
        }

        function escapeHtml(value) {
                const span = document.createElement('span'); span.textContent = value == null ? '' : String(value); return span.innerHTML;
        }

        function renderTabs() {
                const items = [['profile', 'Farmer Profile'], ['add', 'Add Residue'], ['listings', 'My Listings'], ['voice', 'My Voice Assistant'], ['calls', 'Voice History'], ['settings', 'Account Settings']];
                tabs.innerHTML = items.map(([key, label]) => `<button type="button" class="btn out ${activeTab === key ? 'on' : ''}" data-tab="${key}">${label}</button>`).join('');
                tabs.querySelectorAll('[data-tab]').forEach(button => button.addEventListener('click', () => { activeTab = button.dataset.tab; renderTabs(); renderActive(); }));
        }

        async function loadProfile() {
                profile = await api('/api/farmer/profile');
        }

        async function renderProfile() {
                body.innerHTML = `<div class="panel"><h3>Farmer profile</h3><div class="grid"><p><b>${escapeHtml(profile.full_name)}</b><br>${escapeHtml(profile.mobile_number || 'Mobile not provided')}</p><p><b>${escapeHtml(profile.village)}</b><br>${escapeHtml(profile.district)}, ${escapeHtml(profile.state)}</p><p><b>Preferred language</b><br>${escapeHtml(profile.preferred_language)}</p></div></div>`;
        }

        async function renderListings() {
                body.innerHTML = '<div class="panel"><h3>My residue listings</h3><p>Loading…</p></div>';
                const rows = await api('/api/farmer/listings');
                body.innerHTML = rows.length ? rows.map(row => `<article class="panel" style="margin:10px 0"><h4>${escapeHtml(row.residue_type)}</h4><p>${escapeHtml(row.quantity)} ${escapeHtml(row.quantity_unit)} · ${escapeHtml(row.status)}</p><p>${escapeHtml(row.pickup_location || row.village || '')}</p>${row.image_url ? `<img src="${escapeHtml(row.image_url)}" alt="Residue" style="width:100%;max-height:220px;object-fit:cover;border-radius:12px">` : ''}<button class="btn out" data-delete-listing="${row.id}">Delete</button></article>`).join('') : '<div class="panel"><p>No residue listings yet.</p></div>';
                body.querySelectorAll('[data-delete-listing]').forEach(button => button.addEventListener('click', async () => {
                        if (!confirm('Delete this residue listing?')) return;
                        await api(`/api/farmer/listings/${button.dataset.deleteListing}`, { method: 'DELETE' });
                        await renderListings();
                }));
        }

        function residueForm() {
                body.innerHTML = `<div class="panel"><h3>Add Agricultural Residue</h3>
      <form id="residueForm" class="auth-form"><div class="auth-grid">
      <label>Residue Type<select name="residue_type" required><option>Paddy Straw</option><option>Wheat Straw</option><option>Sugarcane Residue</option><option>Cotton Stalks</option><option>Maize Stalks</option><option>Soybean Residue</option><option>Mustard Residue</option><option>Rice Husk</option><option>Groundnut Shells</option><option>Other</option></select></label>
      <label>Quantity<input name="quantity" type="number" min="0.001" step="0.001" required></label>
      <label>Unit<select name="quantity_unit"><option value="kg">kg</option><option value="quintal">quintal</option><option value="tonne">tonnes</option></select></label>
      <label>Moisture level %<input name="moisture_percent" type="number" min="0" max="100" step="0.1"></label>
      <label>Harvest date<input name="harvest_date" type="date"></label><label>Available from<input name="available_from" type="date"></label>
      <label>Village<input name="village" value="${escapeHtml(profile.village)}"></label><label>District<input name="district" value="${escapeHtml(profile.district)}"></label>
      <label>State<select name="state"><option>Maharashtra</option><option>Punjab</option><option>Haryana</option><option>Uttar Pradesh</option><option>Rajasthan</option><option>Gujarat</option><option>Madhya Pradesh</option><option>West Bengal</option><option>Bihar</option><option>Karnataka</option><option>Andhra Pradesh</option><option>Telangana</option><option>Tamil Nadu</option><option>Kerala</option><option>Odisha</option><option>Assam</option><option>Other</option></select></label>
      <label>Pickup location<input name="pickup_location"></label><label>Description<textarea name="description" rows="3"></textarea></label>
      <label>Residue image<input id="residueImageInput" name="image" type="file" accept="image/jpeg,image/png,image/webp"></label>
      <div class="panel" id="residueImagePreviewWrap" style="display:none"><img id="residueImagePreview" alt="Residue preview" style="width:100%;max-height:220px;object-fit:cover;border-radius:12px"></div>
      </div><p class="auth-error" id="residueError" role="alert" hidden></p><button class="btn gold" type="submit">Submit residue</button></form></div>`;
                const form = body.querySelector('#residueForm');
                const imageInput = body.querySelector('#residueImageInput');
                const imagePreviewWrap = body.querySelector('#residueImagePreviewWrap');
                const imagePreview = body.querySelector('#residueImagePreview');
                imageInput.addEventListener('change', () => {
                        const file = imageInput.files[0];
                        if (file) {
                                const reader = new FileReader();
                                reader.onload = () => { imagePreview.src = reader.result; imagePreviewWrap.style.display = 'block'; };
                                reader.readAsDataURL(file);
                        } else {
                                imagePreview.src = ''; imagePreviewWrap.style.display = 'none';
                        }
                });
                form.addEventListener('submit', async event => {
                        event.preventDefault(); const submit = form.querySelector('button[type="submit"]'); const error = form.querySelector('#residueError');
                        submit.disabled = true; submit.textContent = 'Submitting…'; error.hidden = true;
                        try {
                                const response = await api('/api/farmer/listings', { method: 'POST', body: new FormData(form) });
                                window.dispatchEvent(new CustomEvent('khetkosh:listing-created', { detail: response }));
                                alert('Residue listing submitted successfully.');
                                activeTab = 'listings'; renderTabs(); await renderListings();
                        } catch (err) { error.textContent = err.message; error.hidden = false; submit.disabled = false; submit.textContent = 'Submit residue'; }
                });
        }

        function renderVoice() {
                body.innerHTML = `<div class="panel"><h3>My Voice Assistant</h3><p>Use the Retell assistant in the technology section. Voice calls are created securely through FastAPI.</p><button class="btn gold" type="button" id="goRetell">Open Voice Assistant</button></div>`;
                body.querySelector('#goRetell').addEventListener('click', () => document.getElementById('krisha-assistant')?.scrollIntoView({ behavior: 'smooth' }));
        }

        async function renderCalls() {
                body.innerHTML = '<div class="panel"><h3>Voice Call History</h3><p>Loading…</p></div>';
                const rows = await api('/api/farmer/calls');
                const history = rows.length ? rows.map(row => {
                        const transcript = row.transcript ? `<details><summary>View transcript</summary>${row.transcript.map(line => `<p><b>${escapeHtml(line.role)}:</b> ${escapeHtml(line.text)}</p>`).join('')}</details>` : '';
                        const failure = row.failure_reason ? `<p>Failure: ${escapeHtml(row.failure_reason)}</p>` : '';
                        return `<article class="panel" style="margin:10px 0"><h4>${escapeHtml(row.status)} · ${escapeHtml(row.started_at ? new Date(row.started_at).toLocaleString() : 'Unknown date')}</h4><p>Duration: ${escapeHtml(row.duration_seconds ?? 0)} seconds</p><p>${escapeHtml(row.summary || 'Summary pending')}</p>${failure}${transcript}</article>`;
                }).join('') : '<div class="panel"><p>No completed calls yet.</p></div>';
                body.innerHTML = '<div class="panel"><h3>Voice Call History</h3></div>' + history;
        }

        async function renderSettings() {
                body.innerHTML = `<div class="panel"><h3>Account Settings</h3><form id="settingsForm" class="auth-form"><label>Preferred language<select name="preferred_language"><option value="en" ${profile.preferred_language === 'en' ? 'selected' : ''}>English</option><option value="hi" ${profile.preferred_language === 'hi' ? 'selected' : ''}>Hindi</option><option value="mr" ${profile.preferred_language === 'mr' ? 'selected' : ''}>Marathi</option></select></label><button class="btn gold" type="submit">Save language</button></form></div>`;
                body.querySelector('#settingsForm').addEventListener('submit', async event => { event.preventDefault(); const form = new FormData(event.currentTarget); await api('/api/farmer/profile', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ preferred_language: form.get('preferred_language') }) }); await loadProfile(); await renderSettings(); });
        }

        async function renderActive() {
                try {
                        await loadProfile();
                        if (activeTab === 'profile') await renderProfile();
                        if (activeTab === 'add') residueForm();
                        if (activeTab === 'listings') await renderListings();
                        if (activeTab === 'voice') renderVoice();
                        if (activeTab === 'calls') await renderCalls();
                        if (activeTab === 'settings') await renderSettings();
                } catch (error) { body.innerHTML = `<div class="panel"><p role="alert">${escapeHtml(error.message)}</p></div>`; }
        }

        async function activate() {
                if (!sessionStorage.getItem(tokenKey)) { workspace.hidden = true; return; }
                workspace.hidden = false;
                renderTabs(); await renderActive();
        }

        refresh?.addEventListener('click', activate);
        logout?.addEventListener('click', () => { sessionStorage.removeItem(tokenKey); workspace.hidden = true; });
        window.addEventListener('khetkosh:authenticated', activate);
        window.addEventListener('khetkosh:voice-ended', () => { if (activeTab === 'calls') renderCalls(); });
        activate();
})();
