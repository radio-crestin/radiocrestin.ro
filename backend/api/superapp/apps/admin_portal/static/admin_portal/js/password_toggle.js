document.addEventListener('DOMContentLoaded', function() {
  // Find all password toggle buttons
  const toggleButtons = document.querySelectorAll('.password-toggle-btn');
  
  // Add click event listener to each button
  toggleButtons.forEach(button => {
    button.addEventListener('click', function() {
      // Get the target input field
      const targetId = this.getAttribute('data-target-id');
      const passwordInput = document.getElementById(targetId);
      
      if (!passwordInput) return;
      
      // Toggle between password and text type
      if (passwordInput.type === 'password') {
        passwordInput.type = 'text';
        this.querySelector('.eye-open').classList.add('hidden');
        this.querySelector('.eye-closed').classList.remove('hidden');
      } else {
        passwordInput.type = 'password';
        this.querySelector('.eye-open').classList.remove('hidden');
        this.querySelector('.eye-closed').classList.add('hidden');
      }
    });
  });
});

// The copy button (was an inline script in the widget's template: the Content Security Policy blocks those).
document.addEventListener('DOMContentLoaded', function() {
  document.querySelectorAll('.copy-to-clipboard-btn').forEach(button => {
    button.addEventListener('click', function() {
      const inputField = document.getElementById(this.getAttribute('data-target-id'));
      if (!inputField) return;
      navigator.clipboard.writeText(inputField.value)
        .then(() => {
          // Visual feedback that copy was successful, reset after 1.5 seconds
          const originalSvg = this.innerHTML;
          this.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-green-500" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" /></svg>';
          setTimeout(() => {
            this.innerHTML = originalSvg;
          }, 1500);
        })
        .catch(err => {
          console.error('Could not copy text: ', err);
        });
    });
  });
});
