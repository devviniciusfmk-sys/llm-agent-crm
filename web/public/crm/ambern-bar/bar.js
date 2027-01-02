const host=document.querySelector('ambern-nav'),d=host?.shadowRoot?.querySelector('details');
if(d){addEventListener('click',e=>{if(d.open&&!e.composedPath().includes(d))d.open=false});
d.addEventListener('focusout',e=>{if(e.relatedTarget&&!d.contains(e.relatedTarget))d.open=false});
addEventListener('keydown',e=>{if(e.key==='Escape'&&d.open){d.open=false;d.querySelector('summary').focus()}})}
