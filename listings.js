/* PAKK listings: loads listings.json and renders filterable, selectable listing cards.
   Usage: <div id="pakk-listings"></div>  then  <script src="listings.js"></script>
   Optional: <div id="pakk-listings" data-src="listings.json"></div>
   When a home is selected, a "pakk:select" event fires with the listing in event.detail. */
(function () {
  var root = document.getElementById('pakk-listings');
  if (!root) return;

  var VIBES = ['Walkable & lively', 'Quiet & residential', 'Nightlife & dining', 'Green & outdoorsy', 'Family-friendly'];
  var STORE_KEY = 'pakk.selectedListing';
  var state = { all: [], updated: '', maxRent: '', beds: 'any', vibe: 'any', selectedId: null };

  try { state.selectedId = localStorage.getItem(STORE_KEY); } catch (e) {}

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function money(n) { return '$' + Number(n).toLocaleString('en-US'); }
  function bedLabel(b) { return b === 0 ? 'Studio' : b + ' bed'; }
  function bathLabel(b) { return b + ' bath'; }

  function passes(l) {
    if (state.maxRent && l.rent > Number(state.maxRent)) return false;
    if (state.beds !== 'any') {
      var want = Number(state.beds);
      if (want === 3 ? !(l.beds >= 3) : l.beds !== want) return false;
    }
    if (state.vibe !== 'any' && l.vibe !== state.vibe) return false;
    return true;
  }

  // ---- styles ----
  var css = '' +
    '.pl{font-family:inherit;color:#14110F}' +
    '.pl-bar{display:flex;flex-wrap:wrap;gap:.75rem;align-items:flex-end;margin-bottom:1rem}' +
    '.pl-bar label{display:flex;flex-direction:column;font-size:.85rem;font-weight:600;color:#57534E;gap:.25rem}' +
    '.pl-bar input,.pl-bar select{font:inherit;padding:.55rem .7rem;border:1px solid #D6D3D1;border-radius:10px;background:#fff}' +
    '.pl-meta{font-size:.9rem;color:#57534E;margin:.25rem 0 1rem}' +
    '.pl-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:1rem}' +
    '.pl-card{background:#fff;border:2px solid #E7E5E4;border-radius:16px;padding:1.1rem 1.2rem;display:flex;flex-direction:column;gap:.35rem}' +
    '.pl-card.sel{border-color:#0F766E;box-shadow:0 0 0 4px rgba(15,118,110,.15)}' +
    '.pl-vibe{align-self:flex-start;font-size:.78rem;font-weight:600;background:#E3F1EF;color:#0B5A54;padding:.15rem .65rem;border-radius:999px}' +
    '.pl-rent{font-size:1.6rem;font-weight:700;color:#0F766E}.pl-rent small{font-size:.9rem;font-weight:400;color:#57534E}' +
    '.pl-addr{font-weight:600}.pl-facts{font-size:.92rem;color:#57534E}' +
    '.pl-btn{margin-top:.5rem;border:0;border-radius:10px;padding:.6rem 1rem;font:600 .95rem inherit;font-family:inherit;cursor:pointer;background:#0F766E;color:#fff}' +
    '.pl-btn:hover{background:#0B5A54}.pl-btn[aria-pressed="true"]{background:#E3F1EF;color:#0B5A54}' +
    '.pl-detail{background:#E3F1EF;border-radius:16px;padding:1rem 1.2rem;margin-bottom:1rem}' +
    '.pl-detail h3{margin:0 0 .4rem}.pl-detail p{margin:.15rem 0}';
  var style = el('style'); style.textContent = css; document.head.appendChild(style);

  // ---- layout ----
  root.classList.add('pl');
  var bar = el('div', 'pl-bar');
  var detail = el('div');
  var meta = el('div', 'pl-meta');
  var grid = el('div', 'pl-grid');
  root.append(bar, detail, meta, grid);

  function field(labelText, control) {
    var l = el('label', null, labelText); l.appendChild(control); return l;
  }
  var rentIn = el('input'); rentIn.type = 'number'; rentIn.min = '0'; rentIn.step = '50'; rentIn.placeholder = 'Any';
  var bedsSel = el('select');
  [['any', 'Any'], ['0', 'Studio'], ['1', '1 bed'], ['2', '2 beds'], ['3', '3+ beds']].forEach(function (o) {
    var opt = el('option', null, o[1]); opt.value = o[0]; bedsSel.appendChild(opt);
  });
  var vibeSel = el('select');
  var any = el('option', null, 'Any vibe'); any.value = 'any'; vibeSel.appendChild(any);
  VIBES.forEach(function (v) { var o = el('option', null, v); o.value = v; vibeSel.appendChild(o); });
  bar.append(field('Max rent ($/mo)', rentIn), field('Bedrooms', bedsSel), field('Lifestyle vibe', vibeSel));

  rentIn.addEventListener('input', function () { state.maxRent = rentIn.value; render(); });
  bedsSel.addEventListener('change', function () { state.beds = bedsSel.value; render(); });
  vibeSel.addEventListener('change', function () { state.vibe = vibeSel.value; render(); });

  function select(l) {
    state.selectedId = (state.selectedId === l.id) ? null : l.id;
    try {
      if (state.selectedId) localStorage.setItem(STORE_KEY, state.selectedId);
      else localStorage.removeItem(STORE_KEY);
    } catch (e) {}
    if (state.selectedId) {
      document.dispatchEvent(new CustomEvent('pakk:select', { detail: l }));
    }
    render();
  }

  function render() {
    var shown = state.all.filter(passes);
    meta.textContent = 'Showing ' + shown.length + ' of ' + state.all.length + ' real listings' +
      (state.updated ? ' (updated ' + state.updated.slice(0, 10) + ')' : '');

    detail.textContent = '';
    var chosen = state.all.filter(function (l) { return l.id === state.selectedId; })[0];
    if (chosen) {
      var box = el('div', 'pl-detail');
      box.appendChild(el('h3', null, 'Your selected home'));
      box.appendChild(el('p', null, chosen.address));
      box.appendChild(el('p', null, money(chosen.rent) + '/mo \u00b7 ' + bedLabel(chosen.beds) + ' \u00b7 ' + bathLabel(chosen.baths) +
        (chosen.sqft ? ' \u00b7 ' + chosen.sqft.toLocaleString('en-US') + ' sq ft' : '')));
      if (chosen.office) box.appendChild(el('p', null, 'Listed by ' + chosen.office + (chosen.officePhone ? ' \u00b7 ' + chosen.officePhone : '')));
      detail.appendChild(box);
    }

    grid.textContent = '';
    if (!shown.length) { grid.appendChild(el('p', null, 'No homes match those filters. Try a higher rent or Any vibe.')); return; }

    shown.forEach(function (l) {
      var card = el('article', 'pl-card' + (l.id === state.selectedId ? ' sel' : ''));
      if (l.vibe) card.appendChild(el('span', 'pl-vibe', l.vibe));
      var rent = el('div', 'pl-rent', money(l.rent)); rent.appendChild(el('small', null, '/mo')); card.appendChild(rent);
      card.appendChild(el('div', 'pl-addr', l.address));
      var facts = [bedLabel(l.beds), bathLabel(l.baths)];
      if (l.sqft) facts.push(l.sqft.toLocaleString('en-US') + ' sq ft');
      if (l.type) facts.push(l.type);
      card.appendChild(el('div', 'pl-facts', facts.join(' \u00b7 ')));
      if (l.daysOnMarket != null) card.appendChild(el('div', 'pl-facts', 'On the market ' + l.daysOnMarket + (l.daysOnMarket === 1 ? ' day' : ' days')));
      var btn = el('button', 'pl-btn', l.id === state.selectedId ? 'Selected \u2713' : 'Select this home');
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(l.id === state.selectedId));
      btn.addEventListener('click', function () { select(l); });
      card.appendChild(btn);
      grid.appendChild(card);
    });
  }

  meta.textContent = 'Loading listings\u2026';
  fetch(root.getAttribute('data-src') || 'listings.json')
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(function (data) { state.all = data.listings || []; state.updated = data.updated || ''; render(); })
    .catch(function () { meta.textContent = 'Could not load listings.json. Run fetch_listings.py and commit the file.'; });
})();
