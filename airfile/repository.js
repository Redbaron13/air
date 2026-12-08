'use strict';
async function operatorRead(endpoint, payload) {
  const response = await fetch('/api/' + endpoint, {method:'POST',
    headers:{'Content-Type':'application/json','X-Airfile-Session':token},body:JSON.stringify(payload)});
  const result = await response.json();
  if (!response.ok) throw Error(result.error || 'Request failed');
  return result;
}
async function revision(online) {
  const box = $('revision');
  box.textContent = online ? 'Checking GitHub main…' : 'Checking installed files…';
  try {
    const r = await operatorRead('code',{online});
    box.textContent = ['AIRFILE '+r.release, r.changed.length ? 'Changed: '+r.changed.join(', ') : r.files+' release files match',
      'Checkout '+(r.checkout || 'unavailable'),r.comparison,r.upstream ? 'GitHub '+r.upstream : ''].filter(Boolean).join(' · ');
  } catch (e) { box.textContent = e.message; }
}
$('repo-nav').onclick = () => {
  for (const id of ['intake','desk']) $(id).hidden=true;
  for (const id of ['intake-nav','workflow-nav']) $(id).setAttribute('aria-pressed',false);
  $('repository').hidden=false;$('repo-nav').setAttribute('aria-pressed',true);revision(false);
};
$('check-code').onclick=()=>revision(true);
$('lookup-form').onsubmit=async e=>{
  e.preventDefault();
  const box=$('lookup-results');box.textContent='Searching…';
  try {
    const r=await operatorRead('lookup',{query:$('lookup-term').value});
    box.innerHTML=table(['File','Source / delivery','Family','State','Preserved bytes'],r.receipts.map(x=>
      [safe(x.path),safe(x.source)+' / '+safe(x.delivery),safe([x.doc,x.version].filter(Boolean).join(' ')),
       pill(x.status),'<button data-verify="'+safe(x.id)+'">Verify SHA-256</button>']),'No matching receipts.');
    if(r.label){const p=document.createElement('p');p.textContent=r.label.doc+' · label '+r.label.status;box.append(p);}
    if(r.jobs.length)box.insertAdjacentHTML('beforeend',table(['Job','State','Result'],r.jobs.map(x=>
      [safe(x.kind),pill(x.status),safe(x.error || x.result.name || x.result.arc || x.id)]),''));
    for(const item of [...r.products,...r.containers]){
      const p=document.createElement('p');p.textContent=item.container?'Container receipt '+item.container+' → '+item.delivery:
        [item.type,item.crs,item.units,'Master '+item.master,'Sources '+JSON.parse(item.parents).join(', ')].filter(Boolean).join(' · ');box.append(p);
    }
    if(r.limited)box.append('Showing the latest 50 matches per category. Use an exact receipt for older items.');
  } catch(err){box.textContent=err.message}
};
$('lookup-results').onclick=async e=>{
  const b=e.target;if(!b.dataset.verify)return;
  b.disabled=true;
  try{const r=await operatorRead('verify',{receipt:b.dataset.verify});
    b.parentNode.textContent=r.match?'Verified · '+r.bytes+' bytes':'Mismatch. Isolate this copy and recover from a verified backup.';
  }catch(err){b.parentNode.textContent=err.message;}
};
$('handoff').onclick=async()=>{
  try{const r=await operatorRead('handoff',{op:$('master').value});note(r.state+(r.temp_id?' · '+r.temp_id:''));}
  catch(err){note(err.message);}
};

$('compare-batch').onclick=async()=>{
  try{const r=await operatorRead('compare',{batch:$('archive-batch').value});note(r.new_candidates+' new candidates · '+r.unreadable+' unreadable stills');await refresh();}
  catch(err){note(err.message);}
};
