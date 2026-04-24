const params = new URLSearchParams(window.location.search);
const errorKey = params.get("error");
const role = params.get("role");
const roleSelect = document.getElementById("roleSelect");
const errorNode = document.getElementById("registerError");

if (roleSelect && role) {
  roleSelect.value = role;
}

if (errorNode && errorKey) {
  const errorMessages = {
    role: "Please choose a valid role.",
    required: "Username and password are required.",
    mismatch: "Password and confirm password must match.",
    exists: "This username already exists for the selected role.",
  };
  errorNode.textContent = errorMessages[errorKey] || "Unable to register.";
  errorNode.style.display = "block";
}
