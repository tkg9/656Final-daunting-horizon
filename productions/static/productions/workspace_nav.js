// Centres the current section in the phone tab row where CSS scroll-initial-target is missing (Safari, Firefox).
{
  const nav = document.querySelector(".workspace-nav");
  const current = nav && nav.querySelector("[aria-current]");
  if (current && !CSS.supports("scroll-initial-target", "nearest")) {
    document.fonts.ready.then(() => {
      if (nav.scrollWidth <= nav.clientWidth) return;
      const box = nav.getBoundingClientRect();
      const link = current.getBoundingClientRect();
      nav.scrollLeft += link.left - box.left - (box.width - link.width) / 2;
    });
  }
}
