const params = new URLSearchParams(window.location.search);
const hasError = params.get("error") === "invalid";
const errorNode = document.getElementById("loginError");
if (errorNode && hasError) {
  errorNode.style.display = "block";
}

const form = document.querySelector("form");
if (form) {
  form.addEventListener("submit", (e) => {
    const username = form.querySelector('input[name="username"]');
    const password = form.querySelector('input[name="password"]');
    if (!username?.value?.trim() || !password?.value?.trim()) {
      e.preventDefault();
      if (errorNode) {
        errorNode.textContent = "Username and password are required.";
        errorNode.style.display = "block";
      }
    }
  });
}
