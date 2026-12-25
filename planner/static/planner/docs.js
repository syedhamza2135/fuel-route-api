// The list of calls on the API page, drawn by Swagger UI from /api/v1/schema.

const box = document.getElementById("calls");
const night = matchMedia("(prefers-color-scheme: dark)");
const follow = () => document.documentElement.classList.toggle("dark-mode", night.matches);
follow();
night.addEventListener("change", follow);

window.SwaggerUIBundle?.({
  domNode: box,
  url: box.dataset.schema,
  tryItOutEnabled: true,
  displayRequestDuration: true,
  defaultModelsExpandDepth: -1,
  validatorUrl: null, // it would send this page's address to somebody else
});
