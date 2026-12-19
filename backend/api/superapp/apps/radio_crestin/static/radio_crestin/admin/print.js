// The agreements' evidence page (no admin theme) prints with its button: the admin's Content Security Policy
// refuses an inline onclick, so the button only carries data-print.
document.addEventListener('click', (event) => {
    if (event.target.closest('button[data-print]')) window.print();
});
