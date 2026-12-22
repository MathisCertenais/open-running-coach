// Cloudflare Pages advanced-mode worker, run by the edge (never sent to the
// browser). The project answers on its default hostnames
// (coach-running.pages.dev and preview *.coach-running.pages.dev URLs) as well
// as on the canonical custom domain. Redirect the default hostnames to the
// canonical domain so search engines only ever see one host; serve every static
// file from the assets binding for the canonical domain.
const CANONICAL_ORIGIN = "https://running.mathiscertenais.com";
const PROJECT_HOST = "coach-running.pages.dev";

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (
      url.hostname === PROJECT_HOST ||
      url.hostname.endsWith(`.${PROJECT_HOST}`)
    ) {
      const target = new URL(url.pathname + url.search, CANONICAL_ORIGIN);
      return Response.redirect(target.toString(), 301);
    }
    return env.ASSETS.fetch(request);
  },
};
