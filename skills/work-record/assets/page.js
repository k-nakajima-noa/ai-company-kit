
const r=document.documentElement,L=document.getElementById('list'),W=[...document.querySelectorAll('.work')];let y=0,first=true;r.classList.add('js');
const show=()=>{const w=W.find(x=>'#'+x.id===location.hash);if(w&&!r.classList.contains('open'))y=scrollY;W.forEach(x=>x.classList.toggle('on',x===w));r.classList.toggle('open',!!w);
if(w){scrollTo(0,0);if(!first)w.querySelector('h1').focus({preventScroll:true})}else if(!first)scrollTo(0,y);first=false};
addEventListener('hashchange',show);show();
const q=document.getElementById('q'),B=[...L.querySelectorAll('button')];let s='';
const f=()=>{let n=0;for(const g of L.querySelectorAll('.grp')){let k=0;for(const i of g.querySelectorAll('li')){const ok=(!s||i.dataset.s===s)&&i.textContent.includes(q.value.trim());i.hidden=!ok;k+=ok}g.hidden=!k;n+=k}L.querySelector('.empty').hidden=n>0};
q.addEventListener('input',f);B.forEach(b=>b.addEventListener('click',()=>{s=b.dataset.s;B.forEach(x=>x.setAttribute('aria-pressed',x===b));f()}));
