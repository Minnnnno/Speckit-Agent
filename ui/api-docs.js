// Shows one contract in Swagger UI: /api-docs?project=<id>&file=<name>.openapi.json
const query = new URLSearchParams(window.location.search);
const project = query.get('project') ?? '';
const file = query.get('file') ?? '';
if (/^[\w-]+$/.test(project) && /^(systems\/)?[a-z0-9-]+\.openapi\.json$/.test(file)) {
  window.SwaggerUIBundle({ url: `/api/sessions/${project}/spec/${file}`, dom_id: '#docs', deepLinking: false, validatorUrl: null, tryItOutEnabled: true });
} else {
  document.getElementById('docs').textContent = 'That contract does not exist.';
}
