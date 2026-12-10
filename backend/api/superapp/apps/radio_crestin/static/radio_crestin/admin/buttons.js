// Copy and print buttons of the stations list, the update email and the agreements' evidence pages. Inline
// onclick handlers would be refused by the admin's Content Security Policy, so the buttons only carry data-*.
document.addEventListener('click', (event) => {
    const copy = event.target.closest('button[data-copy]');
    if (copy) {
        navigator.clipboard.writeText(copy.dataset.copy).then(() => { copy.textContent = copy.dataset.done; });
        return;
    }
    if (event.target.closest('button[data-print]')) window.print();
});
