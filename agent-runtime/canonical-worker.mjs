import canonicalMap from "../canonical-map.json";
import worker from "./worker.bundle.mjs";

const googleTag = `<script async src="https://www.googletagmanager.com/gtag/js?id=G-WVNVBJ3N7Q"></script>
<script>
window.dataLayer = window.dataLayer || [];
function gtag(){dataLayer.push(arguments);}
gtag('js', new Date());
gtag('config', 'G-WVNVBJ3N7Q', {allow_google_signals: false, allow_ad_personalization_signals: false});
</script>`;

const deferredGoogleTag = `<script>
window.dataLayer = window.dataLayer || [];
function gtag(){dataLayer.push(arguments);}
gtag('js', new Date());
gtag('config', 'G-WVNVBJ3N7Q', {allow_google_signals: false, allow_ad_personalization_signals: false});
function loadAnalytics(){
  const script = document.createElement('script');
  script.async = true;
  script.src = 'https://www.googletagmanager.com/gtag/js?id=G-WVNVBJ3N7Q';
  document.head.appendChild(script);
}
window.addEventListener('load', () => {
  if (location.pathname.startsWith('/pizza-hut-delivery-fee/') || location.pathname.startsWith('/costco-same-day-delivery-fee/') || location.pathname.startsWith('/instacart-delivery-fee/')) {
    setTimeout(loadAnalytics, 8000);
    return;
  }
  if ('requestIdleCallback' in window) requestIdleCallback(loadAnalytics, {timeout: 3000});
  else setTimeout(loadAnalytics, 0);
}, {once: true});
</script>`;

export default {
  async fetch(request, env, context) {
    const url = new URL(request.url);
    if (url.hostname === "www.officialofferlinks.com") {
      url.hostname = "officialofferlinks.com";
      url.protocol = "https:";
      return Response.redirect(url, 301);
    }
    const path = url.pathname.endsWith("/") ? url.pathname : url.pathname + "/";
    const destination = Object.hasOwn(canonicalMap, path) && canonicalMap[path];
    if (destination) {
      return Response.redirect(new URL(destination, "https://officialofferlinks.com"), 301);
    }
    if (url.pathname === "/doordash-promo-code-existing-users/code-comparison.html" ||
        url.pathname === "/doordash-first-order-promo/code-comparison.html" ||
        url.pathname === "/dashpass-cost/comparison.html") {
      const assetUrl = new URL(url.pathname.split("/").at(-1).replace(/\.html$/, "/"), url);
      request = new Request(assetUrl, request);
    }
    const response = await worker.fetch(request, env, context);
    if (url.hostname !== "officialofferlinks.com" || request.method !== "GET" ||
        response.status !== 200 || !response.headers.get("Content-Type")?.includes("text/html")) {
      return response;
    }
    return new HTMLRewriter().on("head", {
      element(head) {
        const deferAnalytics = url.pathname.startsWith("/instacart-delivery-fee/") ||
          url.pathname.startsWith("/target-delivery-fee/") ||
          url.pathname.startsWith("/amazon-fresh-delivery-fee/") ||
          url.pathname.startsWith("/whole-foods-delivery-fee/") ||
          url.pathname.startsWith("/dominos-delivery-fee/") ||
          url.pathname.startsWith("/pizza-hut-delivery-fee/") ||
          url.pathname.startsWith("/costco-same-day-delivery-fee/");
        head.prepend(deferAnalytics ? deferredGoogleTag : googleTag, {html: true});
      },
    }).transform(response);
  },
};
