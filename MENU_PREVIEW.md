# Menu and session preview

The frontend now sends requests to its own `/api` path. Next.js forwards them to
`API_URL` (or the existing `NEXT_PUBLIC_API_URL` as a fallback). This keeps the
HttpOnly, SameSite=Lax session cookie on the frontend domain. No authentication
checks were removed from profile, chat, orders, or staff endpoints.

## Preview deployment

1. Deploy this branch as a Vercel Preview, with `frontend` as the root directory.
2. Set `API_URL` in the Preview environment to the HTTPS FastAPI backend address.
   The variable is read at build time, so redeploy after changing it. If Preview
   already has `NEXT_PUBLIC_API_URL`, that value still works.
3. Use a test backend/database for order testing: a preview frontend pointing at
   the production API will still write real orders there.
4. Open `/menu/demo` for the 12 photographed sample dishes. Orders are disabled
   there and sample IDs are never written to the restaurant database.
5. Open `/menu` for the public live catalog. Sign in again on the preview domain
   to test the profile and Ask Gastro ai; previous backend-domain cookies cannot
   be transferred to the preview domain.

Docker Compose uses `http://backend:8000` for the server-side proxy; local
development defaults to `http://localhost:8000`.

## Checks

For the proxy regression test, install backend dependencies, run
`python backend/tests/serve_proxy_fixture.py`, build/start the frontend using
`API_URL=http://localhost:8000`, then run `node tests/session-proxy.mjs` from
`frontend`. The fixture binds only to loopback, creates a temporary database and
does not use your configured production database. The script exercises both
guest and manager prompts with the built-in deterministic AI fallback.

- Register/login, reload `/auth/me`, retrieve and edit the guest profile.
- Send each of the three dining prompts; test the three manager prompts using
  a staff account. Expired sessions must show a sign-in prompt, not an empty profile.
- A recommendations/report failure must not discard successfully loaded profile/menu data.
- Check category/search, cart quantities/removal, empty results and mobile layout.
- Sample photos: [Foodish](https://github.com/surhud004/Foodish). These are
  illustrative preview assets. Live dishes keep their own uploaded photos;
  dishes without a photo show an explicit placeholder.

The previous guest menu renderer was replaced by `MenuCatalog`. Staff menu
management and recipe editing remain available.
