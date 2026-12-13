/* elGalleryNav (themes/base/templates/ui/gallery/index.html): the section on screen marked in the gallery's left nav
 * (aria-current), as the page scrolls. The nav works without it: plain anchors. */
export function galleryNav() {
  return {
    init() {
      const links = new Map([...this.$root.querySelectorAll("[data-section]")].map((a) => [a.dataset.section, a]));
      const seen = new Map();
      const observer = new IntersectionObserver((entries) => {
        entries.forEach((entry) => seen.set(entry.target.id, entry.isIntersecting));
        const first = [...links.keys()].find((id) => seen.get(id));
        links.forEach((link, id) => link.setAttribute("aria-current", id === first ? "true" : "false"));
      }, { rootMargin: "-80px 0px -60% 0px" });
      links.forEach((_link, id) => {
        const heading = document.getElementById(id);
        if (heading) observer.observe(heading.closest("section") || heading);
      });
      this.observer = observer;
    },
    destroy() {
      this.observer?.disconnect();
    },
  };
}
