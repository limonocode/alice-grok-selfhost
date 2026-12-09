"use strict";

for (const input of document.querySelectorAll("input[type=range][data-options]")) {
  const values = JSON.parse(input.dataset.options);
  const output = input.nextElementSibling;
  input.addEventListener("input", () => {
    const label = values[input.valueAsNumber];
    output.textContent = label;
    input.setAttribute("aria-valuetext", label);
  });
}
const country = document.querySelector("select[name=country]");
country?.addEventListener("change", () => {
  for (const note of document.querySelectorAll("[data-country]")) {
    note.hidden = note.dataset.country !== country.value;
  }
});
