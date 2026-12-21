
(function(){
  document.querySelectorAll('[data-tabs]').forEach(function(t){
    var b=t.querySelectorAll('[role=tab]'),p=t.querySelectorAll('[role=tabpanel]');
    function sel(i){b.forEach(function(x,j){x.setAttribute('aria-selected',j===i?'true':'false');x.tabIndex=j===i?0:-1;p[j].hidden=j!==i;});}
    b.forEach(function(x,i){x.addEventListener('click',function(){sel(i);});
      x.addEventListener('keydown',function(e){var k=e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0;if(k){var n=(i+k+b.length)%b.length;sel(n);b[n].focus();}});});
    t.classList.add('js');sel(0);
  });
  document.querySelectorAll('[data-more]').forEach(function(btn){
    var l=document.getElementById(btn.getAttribute('data-more'));l.classList.add('clip');btn.hidden=false;
    btn.addEventListener('click',function(){l.classList.remove('clip');btn.hidden=true;});
  });
  var f=document.getElementById('find');
  if(f){var items=document.querySelectorAll('.az li');f.addEventListener('input',function(){var q=f.value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
    items.forEach(function(li){li.hidden=q&&li.getAttribute('data-n').indexOf(q)<0;});});}
  var h=decodeURIComponent(location.hash.slice(1));
  if(h){var el=document.getElementById(h);if(el){
    var pan=el.closest('[role=tabpanel]');if(pan){var bt=document.getElementById(pan.getAttribute('aria-labelledby'));if(bt)bt.click();}
    var ol=el.closest('ol.clip');if(ol){ol.classList.remove('clip');var sb=document.querySelector('[data-more="'+ol.id+'"]');if(sb)sb.hidden=true;}
    var d=el.querySelector('details');if(d)d.open=true;el.scrollIntoView({block:'center'});}}
})();

/* HoopsMatic passing — © 2026 Jorge Sierra / HoopsMatic.com — https://hoopsmatic.com
   Original work. Unauthorized copying, reproduction, redistribution or
   derivative use of this code, its text, or its design is prohibited.
   build-id: lineups-passing-2026-12 */
(function(){
  var net=document.querySelector('svg.net');
  if(net){
    var info=document.getElementById('netinfo'),tbl=document.getElementById('pairs');
    var nodes=net.querySelectorAll('.nd'),edges=net.querySelectorAll('.ed');
    function clear(){net.removeAttribute('data-sel');nodes.forEach(function(n){n.classList.remove('on','me');n.setAttribute('aria-pressed','false');});
      edges.forEach(function(e){e.classList.remove('on');});
      if(tbl)tbl.querySelectorAll('tbody tr').forEach(function(r){r.classList.remove('hl','dim');});
      show('ni-idle');}
    function show(tid){var t=document.getElementById(tid);info.replaceChildren(t?t.content.cloneNode(true):'');}
    function pick(n){
      var id=n.getAttribute('data-p');
      if(net.getAttribute('data-sel')===id){clear();return;}
      net.setAttribute('data-sel',id);
      var mates={};
      edges.forEach(function(e){var a=e.getAttribute('data-a'),b=e.getAttribute('data-b');var on=a===id||b===id;e.classList.toggle('on',on);if(on)mates[a===id?b:a]=1;});
      nodes.forEach(function(m){var p=m.getAttribute('data-p');m.classList.toggle('on',p===id||!!mates[p]);m.classList.toggle('me',p===id);m.setAttribute('aria-pressed',p===id?'true':'false');});
      if(tbl)tbl.querySelectorAll('tbody tr').forEach(function(r){var on=r.getAttribute('data-a')===id||r.getAttribute('data-b')===id;r.classList.toggle('hl',on);r.classList.toggle('dim',!on);});
      show('ni-'+id);
      var b=info.querySelector('button');if(b)b.addEventListener('click',clear);
    }
    nodes.forEach(function(n){n.addEventListener('click',function(){pick(n);});
      n.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();pick(n);}});});
  }
  document.querySelectorAll('table[data-sort]').forEach(function(t){
    var ths=t.querySelectorAll('th[data-k]'),tb=t.tBodies[0];
    ths.forEach(function(th,ci){var b=th.querySelector('button');if(!b)return;b.addEventListener('click',function(){
      var asc=th.getAttribute('aria-sort')==='descending',col=+th.getAttribute('data-k'),num=th.classList.contains('n');
      ths.forEach(function(h){h.removeAttribute('aria-sort');});th.setAttribute('aria-sort',asc?'ascending':'descending');
      var rows=Array.prototype.slice.call(tb.rows);
      rows.sort(function(x,y){var a=x.cells[col].getAttribute('data-v')||x.cells[col].textContent,b2=y.cells[col].getAttribute('data-v')||y.cells[col].textContent;
        var c=num?(+a)-(+b2):a.localeCompare(b2);return asc?c:-c;});
      rows.forEach(function(r){tb.appendChild(r);});});});
  });
  var sh=document.querySelector('.share');
  if(sh){var url=sh.getAttribute('data-url'),txt=sh.getAttribute('data-text'),msg=sh.querySelector('.share-msg');
    var f=sh.querySelector('.share-url');f.addEventListener('click',function(){f.select();});
    sh.querySelector('.share-copybtn').addEventListener('click',function(){
      if(navigator.clipboard){navigator.clipboard.writeText(txt+'\n'+url).then(function(){msg.textContent='Text + link copied.';},function(){f.hidden=false;f.select();msg.textContent='Copy blocked here. Select the link above.';});}
      else{f.hidden=false;f.select();msg.textContent='Select the link above to copy it.';}});
    var nb=sh.querySelector('.share-native');
    if(nb&&navigator.share){nb.hidden=false;nb.addEventListener('click',function(){navigator.share({title:document.title,text:txt,url:url}).catch(function(){});});}
  }
  var _hmSig="hm-passing-903b0724-t";
})();
