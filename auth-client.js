/* Farmer account registration/login against the first-party FastAPI API. */
(() => {
        'use strict';
        const modal = document.getElementById('mo');
        const body = document.getElementById('mb');
        const close = document.getElementById('mx');
        if (!modal || !body || !close) return;

        const apiBase = window.KHETKOSH_API_BASE || ((location.hostname === 'localhost' || location.hostname === '127.0.0.1') && location.port !== '8000' ? `${location.protocol}//${location.hostname}:8000` : location.origin);
        const tokenKey = 'khetkosh_access_token';
        let account = null;

        function errorText(data, fallback) {
                if (typeof data?.detail === 'string') return data.detail;
                if (Array.isArray(data?.detail)) return data.detail.map(item => `${item.loc?.slice(-1)[0] || 'Field'}: ${item.msg}`).join(' ');
                return fallback;
        }
        async function api(path, options = {}) {
                const response = await fetch(new URL(path, apiBase), options);
                let data = {};
                try { data = await response.json(); } catch (_) { /* no JSON response */ }
                if (!response.ok) throw new Error(errorText(data, `Request failed (${response.status}).`));
                return data;
        }
        function setNav() {
                document.querySelectorAll('[data-auth]').forEach(button => {
                        button.textContent = account ? 'My account · Sign out' : (button.dataset.authLabel || 'Login / Register');
                });
                const dashboardLink = document.getElementById('navDashLink');
                if (dashboardLink) dashboardLink.hidden = !account;
        }
        function open() {
                modal.classList.add('open');
                modal.setAttribute('aria-hidden', 'false');
        }
        function render(mode = 'login', notice = '') {
                if (mode === 'account' && account) {
                        body.innerHTML = `<h2>Welcome to KhetKosh</h2><p class="auth-note">Signed in as <strong class="auth-email"></strong>.</p><p class="auth-success" role="status">Your account is active. Farmer registration is stored in the connected Supabase PostgreSQL database.</p><div class="auth-actions"><button class="btn dark" type="button" data-auth-close>Close</button><button class="btn out" type="button" data-auth-logout>Sign out</button></div>`;
                        body.querySelector('.auth-email').textContent = account.email;
                        body.querySelector('[data-auth-close]').addEventListener('click', closeModal);
                        body.querySelector('[data-auth-logout]').addEventListener('click', signOut);
                        return;
                }
                const registering = mode === 'register';
                body.innerHTML = `<h2>${registering ? 'Register as a farmer' : 'Sign in to KhetKosh'}</h2>
                        <p class="auth-note">${registering ? 'Create your farmer account. Your details are saved securely in Supabase.' : 'Use your registered email and password.'}</p>
                        ${notice ? `<p class="auth-success" role="status"></p>` : ''}
                        <form class="auth-form" id="authForm" novalidate>
                                ${registering ? `<div class="auth-grid">
                                        <label>Full name<input name="full_name" autocomplete="name" minlength="2" maxlength="120" required></label>
                                        <label>Mobile number<input name="mobile_number" type="tel" autocomplete="tel" minlength="10" maxlength="20" placeholder="10-digit number" required></label>
                                        <label>Village<input name="village" autocomplete="address-level3" maxlength="120" required></label>
                                        <label>District<input name="district" autocomplete="address-level2" maxlength="120" required></label>
                                        <label>State<input name="state" autocomplete="address-level1" maxlength="120" required></label>
                                        <label>Preferred language<select name="preferred_language"><option value="en">English</option><option value="hi">Hindi · हिन्दी</option><option value="mr">Marathi · मराठी</option></select></label>
                                </div>` : ''}
                                <label>Email address<input name="email" type="email" autocomplete="email" maxlength="254" required></label>
                                <label>Password<input name="password" type="password" autocomplete="${registering ? 'new-password' : 'current-password'}" minlength="${registering ? '10' : '1'}" maxlength="128" required>${registering ? '<small>Use at least 10 characters.</small>' : ''}</label>
                                ${registering ? '<label class="auth-check"><input name="contact_consent" type="checkbox"><span>I agree to be contacted about my farmer account.</span></label>' : ''}
                                <p class="auth-error" id="authError" role="alert" hidden></p>
                                <button class="btn gold auth-submit" type="submit">${registering ? 'Create farmer account' : 'Sign in'}</button>
                        </form>
                        <p class="auth-switch">${registering ? 'Already registered?' : 'New to KhetKosh?'} <button type="button" data-auth-switch>${registering ? 'Sign in' : 'Register as farmer'}</button></p>`;
                if (notice) body.querySelector('.auth-success').textContent = notice;
                body.querySelector('[data-auth-switch]').addEventListener('click', () => render(registering ? 'login' : 'register'));
                body.querySelector('#authForm').addEventListener('submit', event => submit(event, registering));
        }
        async function submit(event, registering) {
                event.preventDefault();
                const form = event.currentTarget;
                const error = form.querySelector('#authError');
                const button = form.querySelector('.auth-submit');
                error.hidden = true;
                if (!form.reportValidity()) return;
                button.disabled = true;
                button.textContent = registering ? 'Creating account…' : 'Signing in…';
                const values = Object.fromEntries(new FormData(form).entries());
                const payload = registering ? {
                        email: values.email,
                        password: values.password,
                        full_name: values.full_name.trim(),
                        mobile_number: values.mobile_number.trim(),
                        village: values.village.trim(),
                        district: values.district.trim(),
                        state: values.state.trim(),
                        preferred_language: values.preferred_language,
                        contact_consent: values.contact_consent === 'on'
                } : { email: values.email, password: values.password };
                try {
                        const result = await api(registering ? '/api/auth/register/farmer' : '/api/auth/login', {
                                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
                        });
                        sessionStorage.setItem(tokenKey, result.access_token);
                        account = { email: values.email, user_id: result.user_id, farmer_id: result.farmer_id };
                        setNav();
                        window.dispatchEvent(new CustomEvent('khetkosh:authenticated', { detail: account }));
                        render('account');
                } catch (requestError) {
                        error.textContent = requestError.message;
                        error.hidden = false;
                        button.disabled = false;
                        button.textContent = registering ? 'Create farmer account' : 'Sign in';
                }
        }
        function closeModal() {
                modal.classList.remove('open');
                modal.setAttribute('aria-hidden', 'true');
        }
        function signOut() {
                sessionStorage.removeItem(tokenKey);
                account = null;
                setNav();
                closeModal();
        }
        document.querySelectorAll('[data-auth]').forEach(button => {
                button.dataset.authLabel = button.textContent;
                button.addEventListener('click', () => {
                        const mode = account ? 'account' : button.dataset.auth.toLowerCase();
                        render(mode === 'farmer' ? 'register' : mode);
                        open();
                });
        });
        close.addEventListener('click', closeModal);
        modal.addEventListener('click', event => { if (event.target === modal) closeModal(); });
        document.addEventListener('keydown', event => { if (event.key === 'Escape') closeModal(); });

        const token = sessionStorage.getItem(tokenKey);
        if (token) {
                api('/api/auth/me', { headers: { Authorization: `Bearer ${token}` } })
                        .then(profile => { account = profile; setNav(); window.dispatchEvent(new CustomEvent('khetkosh:authenticated', { detail: profile })); })
                        .catch(() => { sessionStorage.removeItem(tokenKey); });
        }
})();
