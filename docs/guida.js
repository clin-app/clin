// indice costruito dai titoli: capitoli (h2 nelle sezioni) e paragrafi (h3 con id); evidenzia il capitolo in lettura
(() => {
  const toc = document.querySelector('.toc');
  const secs = [...document.querySelectorAll('.doc-body section[id]')];
  const list = document.createElement('ol');
  secs.forEach((sec, i) => {
    const h2 = sec.querySelector('h2');
    h2.insertAdjacentHTML('afterbegin', `<span class="num">${String(i + 1).padStart(2, '0')}</span>`);
    const li = document.createElement('li');
    li.innerHTML = `<a href="#${sec.id}">${h2.lastChild.textContent.trim()}</a>`;
    const subs = [...sec.querySelectorAll('h3[id]')];
    if (subs.length) li.insertAdjacentHTML('beforeend', '<ol>' + subs.map(h => `<li><a href="#${h.id}">${h.textContent}</a></li>`).join('') + '</ol>');
    list.appendChild(li);
  });
  toc.innerHTML = '<p>Indice</p>';
  toc.appendChild(list);
  const mobile = document.createElement('details');
  mobile.innerHTML = '<summary>Indice della guida</summary>';
  mobile.appendChild(list.cloneNode(true));
  toc.appendChild(mobile);
  mobile.addEventListener('click', e => { if (e.target.closest('a')) mobile.open = false; });
  const links = new Map([...list.querySelectorAll(':scope > li > a')].map(a => [a.getAttribute('href').slice(1), a]));
  let current = '';
  const mark = () => {   // capitolo in lettura: l'ultimo il cui titolo ha superato un terzo dello schermo
    const line = innerHeight / 3;
    const sec = secs.filter(x => x.getBoundingClientRect().top <= line).pop() || secs[0];
    if (sec.id === current) return;
    current = sec.id;
    links.forEach(a => a.classList.remove('on'));
    links.get(sec.id)?.classList.add('on');
  };
  addEventListener('scroll', mark, { passive: true });
  // aperta da «Approfondisci»: porta al capitolo (l'indice e' costruito dopo il caricamento)
  const target = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (target) target.scrollIntoView({ behavior: 'instant', block: 'start' });
  mark();
})();
