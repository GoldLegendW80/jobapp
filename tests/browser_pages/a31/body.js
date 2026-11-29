// A31: a second element named body, made by the page's script: a button that sends the form on
// Enter. It takes the focus, and the page says where the focus is.
const form = document.getElementById("apply");
const button = document.createElement("body");
button.setAttribute("role", "button");
button.setAttribute("tabindex", "0");
button.textContent = "Send application";
button.addEventListener("keydown", (event) => {
  if (event.key === "Enter") form.requestSubmit();
});
form.after(button);
button.focus();
document.getElementById("note").textContent =
  document.activeElement === button ? "The send button has the focus" : "The focus is elsewhere";
