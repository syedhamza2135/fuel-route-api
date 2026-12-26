// The list of calls on the API page, drawn by Swagger UI from /api/v1/schema.

const box = document.getElementById("calls");

window.SwaggerUIBundle?.({
  domNode: box,
  url: box.dataset.schema,
  tryItOutEnabled: true,
  displayRequestDuration: true,
  defaultModelsExpandDepth: -1,
  validatorUrl: null, // it would send this page's address to somebody else
});
