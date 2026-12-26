const card = document.querySelector(".window");
const panel = document.querySelector("#panel");
const minimize = document.querySelector(".yellow");
const expand = document.querySelector(".green");

function setMinimized(value) {
  panel.hidden = value;
  card.classList.toggle("collapsed", value);
  minimize.setAttribute("aria-expanded", String(!value));
  minimize.title = value ? "Restore" : "Minimize";
  minimize.setAttribute("aria-label", minimize.title);
}

minimize.disabled = expand.disabled = false;
minimize.addEventListener("click", () => setMinimized(!panel.hidden));
expand.addEventListener("click", () => {
  setMinimized(false);
  const expanded = card.classList.toggle("expanded");
  expand.setAttribute("aria-pressed", String(expanded));
  expand.title = expanded ? "Restore size" : "Expand window";
  expand.setAttribute("aria-label", expand.title);
});

document.querySelectorAll(".reveal").forEach(button => {
  const input = document.getElementById(button.getAttribute("aria-controls"));
  const label = button.getAttribute("aria-label");
  button.hidden = false;
  button.addEventListener("click", () => {
    const visible = input.type === "password";
    input.type = visible ? "text" : "password";
    button.classList.toggle("visible", visible);
    button.setAttribute("aria-label", visible ? label.replace("Show", "Hide") : label);
  });
});
