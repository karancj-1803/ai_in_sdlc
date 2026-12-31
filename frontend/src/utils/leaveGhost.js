// A popup's owner removes it the moment it closes, so the closing animation plays on a
// lifeless copy left in its place. This works for every way of closing one.
const LONGEST_MS = 400;

export const leaveGhost = (layer) => {
  const ghost = layer.cloneNode(true);
  const scrolled = [...layer.querySelectorAll('*')].map((node) => [node.scrollTop, node.scrollLeft]);
  const typed = [...layer.querySelectorAll('input, textarea')].map((node) => node.value);

  queueMicrotask(() => {
    // Still there: React only re-ran the effect (development mode), nothing closed.
    if (layer.isConnected) return;
    ghost.classList.add('modal-leaving');
    ghost.setAttribute('aria-hidden', 'true');
    ghost.inert = true;
    document.body.appendChild(ghost);
    ghost.querySelectorAll('input, textarea').forEach((node, index) => {
      if (node.type !== 'file') node.value = typed[index];
    });
    ghost.querySelectorAll('*').forEach((node, index) => {
      [node.scrollTop, node.scrollLeft] = scrolled[index];
    });
    const remove = () => ghost.remove();
    ghost.addEventListener('animationend', (event) => { if (event.target === ghost) remove(); });
    setTimeout(remove, LONGEST_MS); // a hidden tab never reports the end
  });
};
