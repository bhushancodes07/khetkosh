/* Loads the signed-in farmer's persistent pass and renders its QR code. */
(() => {
        'use strict';
        const apiBase = window.KHETKOSH_API_BASE || ((location.hostname === 'localhost' || location.hostname === '127.0.0.1') && location.port !== '8000' ? `${location.protocol}//${location.hostname}:8000` : location.origin);
        const button = document.getElementById('viewPass');
        const qrBox = document.getElementById('passQrBox');
        if (!button || !qrBox) return;
        let passLoaded = false;

        async function loadPass() {
                const token = sessionStorage.getItem('khetkosh_access_token');
                if (!token) {
                        document.getElementById('passName').textContent = 'Sign in to view your pass';
                        document.getElementById('passStatus').textContent = 'Sign in required';
                        return;
                }
                button.disabled = true;
                button.textContent = 'Loading pass...';
                try {
                        const response = await fetch(new URL('/api/farmer/pass', apiBase), { headers: { Authorization: `Bearer ${token}` } });
                        const result = await response.json().catch(() => ({}));
                        if (!response.ok) throw new Error(result.detail || `Pass request failed (${response.status}).`);
                        document.getElementById('passName').textContent = result.full_name || 'Farmer';
                        document.getElementById('passReg').textContent = result.pass_code;
                        document.getElementById('passVillage').textContent = [result.village, result.district, result.state].filter(Boolean).join(', ');
                        document.getElementById('passStatus').textContent = result.status || 'active';
                        qrBox.replaceChildren();
                        if (window.QRCode) new QRCode(qrBox, { text: result.pass_code, width: 1000, height: 1000, correctLevel: QRCode.CorrectLevel.M });
                        else qrBox.textContent = result.pass_code;
                        passLoaded = true;
                } catch (error) {
                        document.getElementById('passStatus').textContent = error.message;
                } finally {
                        button.disabled = false;
                        button.textContent = passLoaded ? 'Refresh Farmer Pass' : 'View / Lookup Farmer Pass';
                }
        }
        button.addEventListener('click', loadPass);
        window.addEventListener('khetkosh:authenticated', loadPass);
        if (sessionStorage.getItem('khetkosh_access_token')) loadPass();
})();
