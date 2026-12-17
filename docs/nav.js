// Menu: i pannelli si chiudono dopo la scelta, con Esc o cliccando fuori; sul telefono il pulsante apre tutto l'elenco.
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
  addEventListener("scroll", () => nav.classList.toggle("scrolled", scrollY > 8), { passive: true });
}
