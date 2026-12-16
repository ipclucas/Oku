"""out/review.html: a single self-contained page (Leaflet from unpkg) to eyeball the catalog
and copy ready-made override snippets for the videos that need fixing."""
import json

from refs import distance_km, ref_for

CONF_ORDER = {"unresolved": 0, "low": 1, "medium": 2, "high": 3, "manual": 4}
FAR_APART_KM = 150


def _flags(rec, gaz):
    """Reasons a video deserves a human look. Empty list = probably fine."""
    if rec["status"] != "ok":
        return [rec["status"]]
    flags = []
    ids = list(rec["placeIds"]) + ([rec["regionId"]] if rec["regionId"] else [])
    places = [gaz.places[i] for i in ids]
    if rec["confidence"] == "low":
        flags.append("low confidence")
    custom = [p.name for p in places if p.id.startswith("custom:")]
    if custom:
        flags.append("pinned by name lookup: " + ", ".join(custom))
    if rec["source"] == "llm" and rec["geonamesPlaceIds"] and not set(rec["geonamesPlaceIds"]) & set(ids):
        names = ", ".join(gaz.places[i].name for i in rec["geonamesPlaceIds"])
        flags.append("title matching disagrees (it found: %s)" % names)
    spread = max((distance_km(a.lat, a.lon, b.lat, b.lon) for a in places for b in places), default=0)
    if spread > FAR_APART_KM:
        flags.append("places %d km apart" % spread)
    return flags


def _place_json(p):
    return {"id": p.id, "name": p.display_name, "pref": p.prefecture, "lat": round(p.lat, 5), "lon": round(p.lon, 5), "kind": p.kind}


def _snippet(rec, gaz):
    """Override JSON the user can paste into overrides.json (pre-filled with the current guess)."""
    if rec["status"] == "ok":
        entry = {"scope": rec["scope"]}
        if rec["placeIds"]:
            entry["places"] = [ref_for(gaz.places[i], gaz) for i in rec["placeIds"]]
        if rec["scope"] == "region":
            entry["region"] = ref_for(gaz.places[rec["regionId"]], gaz) if rec["regionId"] else None
    else:
        entry = {"scope": "spot", "places": ["Name, Prefecture"]}
    return json.dumps({rec["id"]: entry}, ensure_ascii=False, indent=2)


def render(records, gaz, path, enriched=None):
    rows, places, foreign = [], {}, []
    for r in records:
        if r["status"] == "foreign":
            foreign.append({"id": r["id"], "title": r["title"], "titleEn": r.get("titleEn")})
            continue
        ids = list(r["placeIds"]) + ([r["regionId"]] if r["regionId"] else [])
        for pid in ids:
            places[pid] = _place_json(gaz.places[pid])
            e = (enriched or {}).get(pid, {})
            places[pid].update({k: e[k] for k in ("photos", "offbeat", "access", "accessHub", "wiki", "japanGuideUrl") if k in e})
        state = r["confidence"] if r["status"] == "ok" else r["status"]
        why = ["%s: %s → %s%s" % (m["src"], m["text"], gaz.places[m["place"]].name,
                                   "" if m["quality"] == "clear" else " (%s)" % m["quality"]) for m in r["matches"]]
        rows.append({
            "id": r["id"], "title": r["title"], "titleEn": r.get("titleEn"), "scope": r["scope"], "state": state,
            "source": r["source"], "placeIds": r["placeIds"], "regionId": r["regionId"],
            "why": list(dict.fromkeys(why)), "note": r.get("note", ""),
            "snippet": _snippet(r, gaz) if r["status"] in ("ok", "unresolved", "no-location") else "",
            "exclude": json.dumps({r["id"]: {"exclude": True}}),
            "order": CONF_ORDER.get(state, 5),
            "flags": _flags(r, gaz),
        })
    rows.sort(key=lambda x: (-len(x["flags"]), x["order"], x["title"]))
    data = {"rows": rows, "places": places, "foreign": foreign}
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    with open(path, "w", encoding="utf-8") as f:
        f.write(TEMPLATE.replace("__DATA__", blob))


TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Oku catalog review</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
 :root{--high:#2e9e5b;--medium:#e0a100;--low:#d64545;--manual:#3b6fd6;--unresolved:#888;--bg:#fafafa;--fg:#222;--card:#fff;--line:#ddd}
 @media (prefers-color-scheme:dark){:root{--bg:#1b1b1d;--fg:#e8e8e8;--card:#26262a;--line:#3a3a40}}
 body{margin:0;font:14px/1.4 -apple-system,system-ui,sans-serif;background:var(--bg);color:var(--fg)}
 #map{height:46vh;min-height:280px}
 #bar{display:flex;gap:12px;align-items:center;padding:8px 12px;position:sticky;top:0;z-index:1000;background:var(--card);border-bottom:1px solid var(--line);flex-wrap:wrap}
 #q{flex:1;min-width:200px;padding:6px 8px;font-size:14px}
 .legend span{display:inline-block;margin-right:8px}.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:3px}
 table{border-collapse:collapse;width:100%}
 td,th{padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top;text-align:left}
 tr.row{cursor:pointer}tr.row:hover{background:rgba(128,128,128,.12)}
 td.thumb img{width:120px;height:68px;object-fit:cover;border-radius:4px;display:block}
 .badge{display:inline-block;padding:1px 7px;border-radius:9px;color:#fff;font-size:12px}
 .why{color:#777;font-size:12px;max-width:320px}
 details pre{background:var(--card);border:1px solid var(--line);padding:6px;margin:4px 0;white-space:pre-wrap;word-break:break-all;font-size:12px}
 button{font-size:12px;margin-right:4px}
 .pref{color:#777}a{color:#3b6fd6}
 .en{display:block;font-weight:600;margin:2px 0}
 .regionpin{width:16px;height:16px;border:3px double #fff;box-shadow:0 0 0 2px var(--c);background:var(--c);border-radius:3px}
 #foreign{padding:8px 12px;font-size:12px;color:#777}
 .flag{color:#d64545;font-size:12px;margin-top:4px}.okbox{font-size:12px;display:block;margin-top:6px}
 tr.reviewed{opacity:.5}
</style></head><body>
<div id="bar"><input id="q" placeholder="filter: title, place, prefecture, scope, confidence, id…">
 <label><input type="checkbox" id="hideok"> hide reviewed</label>
 <span class="legend" id="legend"></span><span id="count"></span></div>
<div id="map"></div>
<table><thead><tr><th></th><th>Video</th><th>Scope</th><th>Places</th><th>Check</th><th>Why / override</th></tr></thead><tbody id="rows"></tbody></table>
<details id="foreign"><summary></summary><div id="fl"></div></details>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const D = __DATA__;
const COLORS = {high:'#2e9e5b',medium:'#e0a100',low:'#d64545',manual:'#3b6fd6',unresolved:'#888',excluded:'#888','no-location':'#888'};
const RANK = {low:0,medium:1,high:2,manual:3};
const esc = s => String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
document.getElementById('legend').innerHTML = ['high','medium','low','manual'].map(k=>`<span><i class="dot" style="background:${COLORS[k]}"></i>${k}</span>`).join('')+'<span>▣ region pin</span><span>— route · ┄ multi</span>';

// ---- map
const map = L.map('map').setView([36.5,137.5],5);
// GSI (Japan) tiles: keyless and fine from file:// pages. tile.openstreetmap.org blocks requests
// without a Referer, and CARTO now wants an API key.
L.tileLayer('https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png',{minZoom:5,maxZoom:18,
  attribution:'<a href="https://maps.gsi.go.jp/development/ichiran.html" target="_blank">地理院タイル</a>'}).addTo(map);
const pins = L.layerGroup().addTo(map), lines = L.layerGroup().addTo(map), hl = L.layerGroup().addTo(map);
L.control.layers(null,{Pins:pins,Lines:lines}).addTo(map);
const byPlace = {};   // place id -> {videos:[], worst}
for (const r of D.rows) {
  if (!['high','medium','low','manual'].includes(r.state)) continue;
  const ids = r.scope==='region' ? [r.regionId] : r.placeIds;
  for (const id of ids) { (byPlace[id] ||= {videos:[],worst:'manual',region:false}); const b=byPlace[id];
    b.videos.push(r); if (RANK[r.state] < RANK[b.worst]) b.worst = r.state; if (r.scope==='region') b.region = true; }
  const pts = r.placeIds.map(i=>D.places[i]).filter(Boolean).map(p=>[p.lat,p.lon]);
  if ((r.scope==='route'||r.scope==='multi') && pts.length>1)
    L.polyline(pts,{color:COLORS[r.state],weight:2,opacity:.45,dashArray:r.scope==='multi'?'4 6':null}).addTo(lines);
}
for (const [id,b] of Object.entries(byPlace)) {
  const p = D.places[id]; if (!p) continue;
  const c = COLORS[b.worst];
  const m = b.region
    ? L.marker([p.lat,p.lon],{icon:L.divIcon({className:'',html:`<div class="regionpin" style="--c:${c}"></div>`,iconSize:[16,16]})})
    : L.circleMarker([p.lat,p.lon],{radius:6,color:'#fff',weight:1,fillColor:c,fillOpacity:.9});
  const ph = (p.photos||[]).map(x=>`<img src="${esc(x.src)}" title="${esc(x.caption)} — ${esc(x.credit)}" style="width:72px;height:48px;object-fit:cover;margin:2px 2px 0 0;border-radius:3px">`).join('');
  const info = [p.offbeat!=null && `off-beat ${p.offbeat}/5`, p.access!=null && `access ${p.access}/5 (${esc(p.accessHub.name)}, ${p.accessHub.km} km)`,
    p.wiki && `<a href="${esc(p.wiki.url)}" target="_blank">Wikipedia</a>`, p.japanGuideUrl && `<a href="${esc(p.japanGuideUrl)}" target="_blank">Japan Guide</a>`].filter(Boolean).join(' · ');
  m.bindPopup(`<b>${esc(p.name)}</b> <span class="pref">${esc(p.pref||'')} · ${p.kind}</span><br>`+(ph?`<div>${ph}</div>`:'')+(info?`<div class="pref">${info}</div>`:'')+
    b.videos.map(v=>`<a href="https://www.youtube.com/watch?v=${v.id}" target="_blank">${esc(v.titleEn||v.title)}</a> (${v.scope})`).join('<br>'));
  m.addTo(pins);
}
function focusRow(r) {
  hl.clearLayers();
  const ids = [...r.placeIds, ...(r.regionId?[r.regionId]:[])], pts = ids.map(i=>D.places[i]).filter(Boolean).map(p=>[p.lat,p.lon]);
  if (!pts.length) return;
  pts.forEach(pt=>L.circleMarker(pt,{radius:11,color:'#000',weight:3,fill:false}).addTo(hl));
  if (r.scope==='route'&&pts.length>1) L.polyline(pts,{color:'#000',weight:3}).addTo(hl);
  map.fitBounds(L.latLngBounds(pts).pad(.6),{maxZoom:10});
  document.getElementById('map').scrollIntoView({block:'nearest'});
}

// ---- table
const tbody = document.getElementById('rows');
// "reviewed" ticks live in this browser only (localStorage); they're a checklist, not data.
let reviewed = new Set(); try { reviewed = new Set(JSON.parse(localStorage.getItem('oku-reviewed')||'[]')); } catch(e) {}
const saveReviewed = () => { try { localStorage.setItem('oku-reviewed', JSON.stringify([...reviewed])); } catch(e) {} };
const pl = id => D.places[id];
const placeLabel = id => { const p=pl(id); return p ? `${esc(p.name)} <span class="pref">${esc(p.pref||'')}</span>` : esc(id); };
D.rows.forEach((r,i)=>{
  const tr = document.createElement('tr'); tr.className='row';
  const places = r.scope==='region'
    ? `<b>region:</b> ${placeLabel(r.regionId)}` + (r.placeIds.length?`<br>members: ${r.placeIds.map(placeLabel).join(', ')}`:'')
    : r.placeIds.map((id,k)=>(r.scope==='route'?`${k+1}. `:'')+placeLabel(id)).join('<br>');
  tr.innerHTML = `<td class="thumb"><img loading="lazy" src="https://i.ytimg.com/vi/${r.id}/mqdefault.jpg"></td>
   <td><a href="https://www.youtube.com/watch?v=${r.id}" target="_blank" onclick="event.stopPropagation()">${esc(r.title)}</a>${r.titleEn?`<span class="en">${esc(r.titleEn)}</span>`:'<br>'}<span class="pref">${r.id} · ${esc(r.source)}</span></td>
   <td>${esc(r.scope||'—')}</td><td>${places||'—'}</td>
   <td><span class="badge" style="background:${COLORS[r.state]||'#888'}">${esc(r.state)}</span>
     ${r.flags.map(f=>`<div class="flag">⚠ ${esc(f)}</div>`).join('')}
     <label class="okbox" onclick="event.stopPropagation()"><input type="checkbox" class="ok"> reviewed</label></td>
   <td class="why">${r.why.map(esc).join('<br>')}${r.note?'<br><i>'+esc(r.note)+'</i>':''}
     <details onclick="event.stopPropagation()"><summary>override</summary>
      <pre>${esc(r.snippet)}</pre><button data-c="s">copy</button>
      <pre>${esc(r.exclude)}</pre><button data-c="x">copy (exclude)</button></details></td>`;
  tr.addEventListener('click',()=>focusRow(r));
  tr.querySelectorAll('button').forEach(b=>b.addEventListener('click',e=>{e.stopPropagation();navigator.clipboard.writeText(b.dataset.c==='s'?r.snippet:r.exclude);b.textContent='copied';}));
  const ok = tr.querySelector('.ok'); ok.checked = reviewed.has(r.id); tr.classList.toggle('reviewed', ok.checked);
  ok.addEventListener('change',()=>{ ok.checked?reviewed.add(r.id):reviewed.delete(r.id); saveReviewed(); tr.classList.toggle('reviewed',ok.checked); filt(); });
  r._tr = tr; r._text = (r.title+' '+(r.titleEn||'')+' '+r.id+' '+r.scope+' '+r.state+' '+r.source+' '+[...r.placeIds,r.regionId].filter(Boolean).map(id=>{const p=pl(id);return p?p.name+' '+(p.pref||''):id}).join(' ')).toLowerCase();
  tbody.appendChild(tr);
});
const q = document.getElementById('q'), cnt = document.getElementById('count');
const hideok = document.getElementById('hideok');
function filt(){ const t=q.value.toLowerCase().trim(); let n=0;
  for (const r of D.rows){ const ok=(!t||r._text.includes(t)) && !(hideok.checked && reviewed.has(r.id)); r._tr.style.display=ok?'':'none'; if(ok)n++; }
  cnt.textContent = `${n} shown · ${D.rows.filter(r=>r.flags.length).length} flagged · ${reviewed.size} reviewed / ${D.rows.length}`; }
q.addEventListener('input',filt); hideok.addEventListener('change',filt); filt();
const fd = document.getElementById('foreign');
fd.querySelector('summary').textContent = `Skipped as non-Japan (${D.foreign.length}) — override them if one is wrong`;
document.getElementById('fl').innerHTML = D.foreign.map(f=>`<div><a href="https://www.youtube.com/watch?v=${f.id}" target="_blank">${esc(f.title)}</a>${f.titleEn?' — '+esc(f.titleEn):''} <span class="pref">${f.id}</span></div>`).join('');
</script></body></html>
"""
