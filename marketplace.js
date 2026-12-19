(() => {
        'use strict';
        const apiBase = window.KHETKOSH_API_BASE || 'http://127.0.0.1:8000';
        const grid = document.getElementById('list');
        if (!grid) return;

        let listings = [];

        function escapeHtml(value) {
                const span = document.createElement('span');
                span.textContent = value == null ? '' : String(value);
                return span.innerHTML;
        }

        function formatTonne(quantity, unit) {
                if (unit === 'kg') return `${quantity} kg`;
                if (unit === 'quintal') return `${quantity} quintal`;
                return `${quantity} tonne${quantity === 1 ? '' : 's'}`;
        }

        function statusLabel(status) {
                const labels = {
                        pending_verification: 'Pending',
                        verified: 'Verified',
                        available: 'Available',
                        sold: 'Sold'
                };
                return labels[status] || status || 'Pending';
        }

        function renderCards(rows) {
                if (!rows.length) {
                        grid.innerHTML = '<div class="panel"><h3>No listings found</h3><p>Submit an agricultural residue listing from the farmer dashboard.</p></div>';
                        return;
                }
                grid.innerHTML = rows.map(row => `
      <article class="panel" style="overflow:hidden">
        ${row.image_url ? `<img src="${escapeHtml(row.image_url)}" alt="${escapeHtml(row.residue_type)} residue" style="width:100%;height:180px;object-fit:cover;border-radius:12px;margin-bottom:12px">` : '<div style="height:150px;border-radius:12px;background:#eef4e8;display:grid;place-items:center;font-size:2.5rem">🌾</div>'}
        <span class="demo">${escapeHtml(statusLabel(row.status))}</span>
        <h3>${escapeHtml(row.residue_type)}</h3>
        <p><b>${formatTonne(row.quantity, row.quantity_unit)}</b> · ${escapeHtml(row.quantity_tonnes)} tonnes</p>
        <p>${escapeHtml(row.village)}, ${escapeHtml(row.district)}, ${escapeHtml(row.state)}</p>
        ${row.pickup_location ? `<p><b>Pickup:</b> ${escapeHtml(row.pickup_location)}</p>` : ''}
        ${row.moisture_percent != null ? `<p><b>Moisture:</b> ${escapeHtml(row.moisture_percent)}%</p>` : ''}
        ${row.available_from ? `<p><b>Available from:</b> ${escapeHtml(row.available_from)}</p>` : ''}
        ${row.description ? `<p>${escapeHtml(row.description)}</p>` : ''}
        <div class="row"><span>Estimated price</span><b>₹${escapeHtml(row.estimated_price_per_tonne.toLocaleString('en-IN'))}/tonne</b></div>
        <div class="row"><span>Estimated value</span><b>₹${escapeHtml(row.estimated_total_value.toLocaleString('en-IN'))}</b></div>
      </article>
    `).join('');
        }

        function filterCards() {
                const search = (document.getElementById('q')?.value || '').trim().toLowerCase();
                const location = document.getElementById('fl')?.value || '';
                const residueType = document.getElementById('ft')?.value || '';
                const maxPrice = Number(document.getElementById('fp')?.value || 0);
                const minQuantity = Number(document.getElementById('fq')?.value || 0);

                const filtered = listings.filter(row => {
                        const haystack = `${row.residue_type} ${row.crop_type} ${row.description || ''} ${row.village} ${row.district} ${row.state}`.toLowerCase();
                        if (search && !haystack.includes(search)) return false;
                        if (location && !`${row.village} ${row.district} ${row.state}`.toLowerCase().includes(location.toLowerCase())) return false;
                        if (residueType) {
                                const category = `${row.residue_type} ${row.crop_type}`.toLowerCase();
                                if (residueType === 'Straw' && !category.includes('straw')) return false;
                                if (residueType === 'Stalk' && !category.includes('stalk')) return false;
                                if (residueType === 'Shell' && !category.includes('shell')) return false;
                                if (residueType === 'Bagasse' && !category.includes('bagasse') && !category.includes('sugarcane')) return false;
                        }
                        if (maxPrice && row.estimated_price_per_tonne > maxPrice) return false;
                        if (minQuantity && row.quantity_tonnes < minQuantity) return false;
                        return true;
                });
                renderCards(filtered);
        }

        function populateFilters() {
                const locationSelect = document.getElementById('fl');
                if (locationSelect) {
                        const locations = [...new Set(listings.flatMap(row => [row.village, row.district, row.state].filter(Boolean)))].sort();
                        locationSelect.innerHTML = '<option value="">All locations</option>' + locations.map(location => `<option value="${escapeHtml(location)}">${escapeHtml(location)}</option>`).join('');
                }

                const residueSelect = document.getElementById('er');
                if (residueSelect) {
                        const types = [...new Set(listings.map(row => row.residue_type).filter(Boolean))].sort();
                        residueSelect.innerHTML = types.map(type => `<option value="${escapeHtml(type)}">${escapeHtml(type)}</option>`).join('') || '<option>Paddy Straw</option><option>Wheat Straw</option><option>Sugarcane Residue</option><option>Cotton Stalks</option><option>Other</option>';
                }

                const locationEstimate = document.getElementById('el');
                if (locationEstimate) {
                        const locations = [...new Set(listings.flatMap(row => [row.village, row.district, row.state].filter(Boolean)))].sort();
                        locationEstimate.innerHTML = locations.map(location => `<option value="${escapeHtml(location)}">${escapeHtml(location)}</option>`).join('') || '<option value="Maharashtra">Maharashtra</option><option value="Punjab">Punjab</option><option value="Haryana">Haryana</option>';
                }
        }

        function calculateEstimate() {
                const residue = document.getElementById('er')?.value || 'Paddy Straw';
                const quantityInput = Number(document.getElementById('eq')?.value || 0);
                const unitFactor = Number(document.getElementById('eu')?.value || 1);
                const quality = Number(document.getElementById('ek')?.value || 1);
                let base = 2200;
                const lower = residue.toLowerCase();
                if (lower.includes('rice') || lower.includes('paddy')) base = 2300;
                else if (lower.includes('wheat')) base = 2100;
                else if (lower.includes('sugarcane')) base = 1900;
                else if (lower.includes('cotton')) base = 2700;
                else if (lower.includes('maize')) base = 2400;
                else if (lower.includes('groundnut') || lower.includes('shell')) base = 2600;

                const tonnes = quantityInput * unitFactor;
                const residueValue = tonnes * base * quality;
                const transport = tonnes * 650;
                const commission = residueValue * 0.04;
                const handling = residueValue * 0.03;
                const net = residueValue - commission - handling - transport;

                const output = document.getElementById('eo');
                if (output) {
                        output.innerHTML = `
        <div class="row"><span>Estimated residue value</span><b>₹${Math.round(residueValue).toLocaleString('en-IN')}</b></div>
        <div class="row"><span>Transport estimate</span><b>₹${Math.round(transport).toLocaleString('en-IN')}</b></div>
        <div class="row"><span>Commission (4%)</span><b>₹${Math.round(commission).toLocaleString('en-IN')}</b></div>
        <div class="row"><span>Handling (3%)</span><b>₹${Math.round(handling).toLocaleString('en-IN')}</b></div>
        <div class="row"><span>Estimated net</span><b>₹${Math.round(net).toLocaleString('en-IN')}</b></div>`;
                }
        }

        async function loadListings() {
                grid.innerHTML = '<div class="panel"><p>Loading residue listings…</p></div>';
                try {
                        const response = await fetch(`${apiBase}/api/public/listings`);
                        if (!response.ok) throw new Error(`Listing request failed (${response.status}).`);
                        listings = await response.json();
                        populateFilters();
                        filterCards();
                        calculateEstimate();
                } catch (error) {
                        grid.innerHTML = `<div class="panel"><h3>Listings unavailable</h3><p>${escapeHtml(error.message)}</p></div>`;
                }
        }

        ['q', 'fl', 'ft', 'fp', 'fq'].forEach(id => document.getElementById(id)?.addEventListener('input', filterCards));
        ['eq', 'eu', 'ek', 'er', 'el'].forEach(id => document.getElementById(id)?.addEventListener('input', calculateEstimate));
        document.getElementById('eq')?.addEventListener('change', calculateEstimate);
        document.getElementById('eu')?.addEventListener('change', calculateEstimate);
        document.getElementById('ek')?.addEventListener('change', calculateEstimate);
        document.getElementById('er')?.addEventListener('change', calculateEstimate);
        document.getElementById('el')?.addEventListener('change', calculateEstimate);

        window.addEventListener('khetkosh:listing-created', loadListings);
        window.addEventListener('khetkosh:authenticated', loadListings);
        loadListings();
})();
