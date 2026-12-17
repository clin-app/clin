// Menu: i pannelli si aprono al passaggio del mouse o con un clic, si chiudono dopo la scelta, con Esc o cliccando fuori; sul telefono il pulsante apre tutto l'elenco.
const nav = document.querySelector(".topnav"), burger = nav?.querySelector(".nav-burger");
if (burger) {
  const groups = [...nav.querySelectorAll(".nav-g")];
  const toggle = (on) => { nav.classList.toggle("aperto", on); burger.setAttribute("aria-expanded", on); };
  const close = () => { groups.forEach((g) => { g.open = false; }); toggle(false); };
  burger.addEventListener("click", () => toggle(!nav.classList.contains("aperto")));
  nav.querySelectorAll("a").forEach((a) => a.addEventListener("click", close));
  // l'attributo name rende i pannelli esclusivi solo nei browser recenti
  groups.forEach((g) => g.addEventListener("toggle", () => { if (g.open) groups.forEach((o) => { if (o !== g) o.open = false; }); }));
  document.addEventListener("click", (e) => { if (!e.target.closest(".nav-p, .nav-g > summary, .nav-burger, .nav-gruppi")) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  // col mouse i pannelli si aprono al passaggio e si chiudono uscendo dalla barra; la breve attesa evita aperture per sbaglio.
  // Dito, tastiera e menu del telefono restano a clic
  let attesa;
  const colMouse = (e) => e.pointerType === "mouse" && getComputedStyle(burger).display === "none";
  const fra = (ms, cosa) => { clearTimeout(attesa); attesa = setTimeout(cosa, ms); };
  groups.forEach((g) => {
    let sopra = false;
    g.addEventListener("pointerenter", (e) => { if (colMouse(e)) { sopra = true; fra(90, () => { g.open = true; }); } });
    g.addEventListener("pointerleave", () => { sopra = false; });
    // il clic dopo il passaggio non deve richiudere cio' che si e' appena aperto
    g.firstElementChild.addEventListener("click", (e) => { if (sopra && e.detail) { e.preventDefault(); clearTimeout(attesa); g.open = true; } });
  });
  nav.querySelectorAll(".brand, .nav-gruppi > a, .nav-actions").forEach((a) => a.addEventListener("pointerenter", (e) => { if (colMouse(e)) fra(90, close); }));
  nav.addEventListener("pointerleave", (e) => { if (colMouse(e)) fra(250, close); });
  nav.addEventListener("pointerenter", () => clearTimeout(attesa));
  addEventListener("scroll", () => nav.classList.toggle("scrolled", scrollY > 8), { passive: true });
}
