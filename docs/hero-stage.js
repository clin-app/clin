'use strict';
/* Apertura: lo stesso foglio nelle due versioni, l'originale e la copia che riceve l'IA. Le due versioni stanno una
   sull'altra, cosi' il riquadro non cambia altezza. All'arrivo passa una volta da sola alla copia, poi decide chi guarda. */
(() => {
  const box = document.querySelector('.confronto');
  if (!box) return;
  const copy = box.querySelector('.foglio'), buttons = [...box.querySelectorAll('button')];
  const original = copy.cloneNode(true);
  original.classList.add('originale');
  copy.before(original);
  const show = (ai) => {
    box.classList.toggle('ia', ai);
    buttons.forEach((b, i) => b.setAttribute('aria-pressed', i === Number(ai)));
  };
  let timer = 0;
  buttons.forEach((b, i) => b.addEventListener('click', () => { clearTimeout(timer); show(i === 1); }));
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  show(false);
  new IntersectionObserver(([e], io) => {
    if (!e.isIntersecting) return;
    io.disconnect();
    timer = setTimeout(() => show(true), 1800);
  }, { threshold: .4 }).observe(box);
})();
