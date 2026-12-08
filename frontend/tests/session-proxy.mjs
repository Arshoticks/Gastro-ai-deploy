// Run against a disposable local backend (see MENU_PREVIEW.md).
import assert from 'node:assert/strict';
const base = process.env.PROXY_TEST_URL || 'http://localhost:3000';
assert.ok(['localhost', '127.0.0.1'].includes(new URL(base).hostname), 'Only disposable local test servers are allowed');
let cookie = '';
async function request(path, body, method = body ? 'POST' : 'GET', expected = 200) {
  const response = await fetch(`${base}/api${path}`, {
    method, headers: { 'Content-Type': 'application/json', ...(cookie ? { Cookie: cookie } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  assert.equal(response.status, expected, `${method} ${path}: ${response.status}`);
  const setCookie = response.headers.get('set-cookie');
  if (setCookie) {
    assert.match(setCookie, /HttpOnly/i); assert.match(setCookie, /SameSite=lax/i);
    assert.doesNotMatch(setCookie, /Domain=/i);
    cookie = setCookie.split(';')[0];
  }
  return response.status === 204 ? null : response.json();
}
await request('/auth/me', undefined, 'GET', 401);
const email = `preview-${Date.now()}@example.test`;
const password = 'local-test-password-12345';
const guest = await request('/auth/register', { name: 'Preview Guest', email, password }, 'POST', 201);
assert.ok(cookie.startsWith('gasto_session='));
assert.equal((await request('/auth/me')).id, guest.id);
const profile = await request(`/customers/${guest.customer_id}`);
assert.equal(profile.name, 'Preview Guest');
await request(`/customers/${guest.customer_id}/preferences`, {
  name: 'Updated Preview Guest', allergies: [], diet: 'No restriction', notes: 'Proxy regression',
  cuisine_preferences: [], favorite_dishes: [], disliked_ingredients: [], budget_min: 0, budget_max: 5000, spice_level: 1,
}, 'PUT');
assert.equal((await request(`/customers/${guest.customer_id}`)).name, 'Updated Preview Guest');
const menu = await request('/menu'); assert.ok(menu.length);
await request(`/menu/recommendations?customer_id=${guest.customer_id}`);
for (const message of ['Show me dishes that match my profile', 'What ingredients are in a dish?', 'Recommend something within my budget']) {
  const result = await request('/chat', { message, assistant_mode: 'dining', customer_id: guest.customer_id, history: [] });
  assert.ok(result.answer); console.log(`PASS guest prompt: ${message}`);
}
await request('/orders', { item_id: menu[0].id, quantity: 2 });
await request('/auth/logout', {}, 'POST', 204);
await request('/auth/me', undefined, 'GET', 401);
await request('/auth/login', {email,password});
assert.equal((await request('/auth/me')).id, guest.id);
await request('/auth/logout', {}, 'POST', 204);
await request('/auth/login', {email:'manager@example.test',password});
for (const message of ["Summarize this month's performance", 'Which dishes sold best this month?', 'Are any inventory items running low?']) {
  const result = await request('/chat', { message, assistant_mode: 'restaurant', history: [] });
  assert.ok(result.answer); console.log(`PASS manager prompt: ${message}`);
}
cookie = 'gasto_session=expired-invalid-token';
await request('/auth/me', undefined, 'GET', 401);
await request('/chat', {message:'Hello',assistant_mode:'dining',history:[]}, 'POST', 401);
console.log('PASS same-origin cookie, profile edit, recommendations, order, logout/login, invalid session');
