'use strict';
const chosen=new Map(), autoModules=[['render_auto','Render finished masters','Source: finished-masters'],['archive_auto','Seal classified batches','Sources: archive-ordinary and archive-restricted'],['backup_auto','Copy sealed archives','Restricted → A. Ordinary → B.']];
function switchDesk(open){$('repository').hidden=true;$('repo-nav').setAttribute('aria-pressed',false);$('intake').hidden=open;$('desk').hidden=!open;$('workflow-nav').setAttribute('aria-pressed',open);$('intake-nav').setAttribute('aria-pressed',!open);if(state)drawDesk(state)}
$('intake-nav').onclick=()=>switchDesk(false);$('workflow-nav').onclick=()=>switchDesk(true);
function selectOptions(id,pairs){let el=$(id),prev=el.value,html=pairs.map(([v,n])=>'<option value="'+safe(v)+'">'+safe(n)+'</option>').join('');if(el.innerHTML!==html){el.innerHTML=html;if(pairs.some(x=>x[0]===prev))el.value=prev}}
async function workflow(action,args){try{
 const r=await fetch('/api/workflow',{method:'POST',headers:{'Content-Type':'application/json','X-Airfile-Session':token},body:JSON.stringify({action,...args})});
 const result=await r.json();if(!r.ok)throw Error(result.error||'Request failed');
 note(result.docs?result.docs.length+' label reservations available in Paper labels.':result.doc?'Reserved '+result.doc:result.id?'Job queued or already recorded.':'Decision recorded.');
 if(result.docs){const a=document.createElement('a');a.href='/sheet/'+encodeURIComponent(args.key);a.target='_blank';a.rel='noopener';a.textContent='Print unused labels in this series';$('sheet').replaceChildren(a)}
 if(result.url){$('details').replaceChildren();const a=document.createElement('a');a.href=result.url;a.textContent='Download approved client ZIP';$('details').append(a);$('modal').querySelector('h2').textContent='Delivery link · 14 days';$('modal').showModal()}
 await refresh();return true
}catch(e){note(e.message);return false}}
$('modal').addEventListener('close',()=>{$('modal').querySelector('h2').textContent='Receipt detail'});
function btn(action,id,caption,extra=''){return '<button data-wf="'+action+'" data-id="'+safe(id)+'" '+extra+'>'+safe(caption)+'</button>'}
function drawDesk(s){$('secret-box').hidden=!s.workflows.restore_secret;$('handoff').hidden=!s.workflows.analysis;
 const w=s.workflows;if(!w||$('desk').hidden)return;const done=k=>w.jobs.filter(j=>j.kind===k&&j.status==='complete');
 $('authority').textContent=w.authority==='local'?'Local pilot ID authority':'External bamid · '+w.authority;
 const media=new Map();for(const r of s.receipts){if(r.kind==='media'&&r.status==='preserved'&&/\.(ppm|png|jpe?g|tiff?|mov|mp4)$/i.test(r.path))media.set(r.operation,r.path)}
 selectOptions('master',[...media]);selectOptions('archive-batch',s.batches.filter(b=>b.total===b.received).map(b=>[b.id,b.source+' / '+b.delivery]));
 $('auto').innerHTML=autoModules.map(([key,t,desc])=>'<label class="switch"><span>'+t+'<small>'+desc+'</small></span><input type="checkbox" data-auto="'+key+'" '+(s.config[key]==='1'?'checked':'')+'></label>').join('');
 $('renders').innerHTML=table(['Select','Review rendition','Client policy'],done('render').map(j=>['<input type="checkbox" aria-label="Select '+safe(j.result.webid)+'" data-pick="'+j.id+'" '+(chosen.get(j.id)===j.result.hash?'checked':'')+'>','<a href="/rendition/'+j.id+'" target="_blank" rel="noopener">'+safe(j.result.webid)+'</a><small>'+safe(j.result.hash.slice(0,16))+'</small>',btn('policy',j.params.op,w.blocked.includes(j.params.op)?'Blocked · clear':'Block delivery')+(j.result.name.endsWith('.mp4')?btn('frames',j.id,'Extract IVIDs'):'')]),'Rendered previews will appear here.');
 $('deliveries').innerHTML=done('deliver').length?table(['Client set','Access'],done('deliver').map(j=>[safe(j.result.delivery),btn('link',j.id,'Get link')+btn('revoke',j.id,'Revoke')]),''):'';
 $('labels').innerHTML=table(['Label','State'],w.labels.map(l=>[l.status==='void'?safe(l.doc):'<a target="_blank" rel="noopener" href="/label/'+l.asn+'">'+safe(l.doc)+'</a>',pill(l.status)+(l.status==='reserved'?btn('void',l.doc,'Void'):'')]),'No reservations yet.');
 $('archives').innerHTML=table(['Sealed package','Verified copy'],done('archive').map(j=>[safe(j.result.arc)+'<small>'+safe(j.result.classification)+' · '+j.result.members+' files</small>',w.targets.filter(t=>j.result.classification==='ordinary'||t==='A').map(t=>btn('protect',j.id,'Copy to '+t,'data-tier="'+t+'"')).join('')||'Configure eligible target']),'No sealed packages.');
 $('backups').innerHTML=done('protect').length?table(['Protected copy','Restore to scratch'],done('protect').map(j=>[safe(j.result.arc)+'<small>Tier '+j.result.tier+' · '+safe(j.result.hash.slice(0,16))+'</small>',btn('restore',j.id,'Authorize restore')]),''):'';
 $('restores').innerHTML=done('restore').length?table(['Restore evidence','Verified members'],done('restore').map(j=>[safe(j.result.arc)+'<small>'+safe(j.result.evidence_at)+'</small>',String(j.result.restored)]),''):'';
 $('holds').innerHTML=w.holds.length?table(['Held intake','Reason','Action'],w.holds.map((h,i)=>[safe(h.path),safe(h.note),h.doc?btn('approve-version',i,'Approve changed scan'):btn('retry-intake',i,'Recheck')]),''):'';
 $('candidates').innerHTML=table(['Candidate SHA-256 pair','Distance (of 64)','Decision'],w.candidates.map(x=>[[x.first,x.second].map(h=>'<a href="/candidate-image/'+safe(h)+'" target="_blank" rel="noopener">'+safe(h.slice(0,16))+'</a>').join(' / '),String(x.distance),safe(x.status)+' '+(x.status==='review'?btn('related',x.id,'Related')+btn('distinct',x.id,'Distinct'):btn('reopen',x.id,'Reopen'))]),'No candidate pairs recorded.');
 $('jobs').innerHTML=table(['Job','State','Outcome'],w.jobs.map(j=>[safe(j.kind)+'<small>'+safe(j.id.slice(0,12))+'</small>',pill(j.status),j.error?safe(j.error)+'<small>'+safe(j.remedy)+'</small> '+btn('retry-job',j.id,'Retry'):safe(j.result.name||j.result.arc||'')]),'No background jobs.');
}
window.drawDesk=drawDesk;
$('desk').onchange=async e=>{let x=e.target;if(x.dataset.pick){const j=state.workflows.jobs.find(j=>j.id===x.dataset.pick);if(x.checked)chosen.set(j.id,j.result.hash);else chosen.delete(j.id)}if(x.dataset.auto){await post('modules',{key:x.dataset.auto,enabled:x.checked});refresh()}};
$('reserve').onsubmit=async e=>{e.preventDefault();const count=Number($('label-count').value);await workflow(count===1?'reserve':'reserve-series',{key:$('reservation').value,count})};
$('render').onclick=()=>workflow('render',{op:$('master').value});
$('release').onclick=async()=>{if(!chosen.size){note('Choose and review at least one rendition.');return}if(await workflow('deliver',{job:$('client').value,release_key:$('release-key').value,items:[...chosen].map(([id,hash])=>({id,hash}))})){chosen.clear();drawDesk(state)}};
$('seal').onclick=()=>workflow('archive',{batch:$('archive-batch').value,class:$('archive-class').value});
$('desk').addEventListener('click',e=>{const b=e.target;if(!b.dataset.wf)return;const a=b.dataset.wf,id=b.dataset.id;
 if(['related','distinct','reopen'].includes(a)){const reason=prompt('Reason for this comparison decision');if(reason)workflow('candidate',{id,reason,decision:a==='reopen'?'review':a})}
 else if(a==='frames')workflow(a,{render:id});
 else if(a==='policy')workflow(a,{op:id,blocked:!state.workflows.blocked.includes(id)});
 else if(a==='approve-version'){const h=state.workflows.holds[Number(id)];if(confirm('Accept this scan as a new version of '+h.doc+'?\n'+h.path+'\n'+h.hash))workflow(a,h)}
 else if(a==='retry-intake'){const h=state.workflows.holds[Number(id)];workflow(a,{batch:h.batch,path:h.path})}
 else if(a==='protect')workflow(a,{archive:id,tier:b.dataset.tier});
 else if(a==='restore'){const j=state.workflows.jobs.find(x=>x.id===id);if(window.confirm('Restore '+j.result.arc+' to isolated scratch?\nTier '+j.result.tier+' · target '+j.result.target+'\nSHA-256 '+j.result.hash)){const authorization=$('restore-secret').value;$('restore-secret').value='';workflow(a,{backup:id,hash:j.result.hash,approve:true,drill:crypto.randomUUID(),authorization})}}
 else if(a==='void')workflow(a,{doc:id});else workflow(a,{id})});
