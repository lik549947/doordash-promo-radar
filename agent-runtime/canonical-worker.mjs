import canonicalMap from "../canonical-map.json";
import worker from "./worker.bundle.mjs";

export default {
  fetch(request, env, context) {
    const url = new URL(request.url);
    const path = url.pathname.endsWith("/") ? url.pathname : url.pathname + "/";
    const destination = Object.hasOwn(canonicalMap, path) && canonicalMap[path];
    if (destination) {
      return Response.redirect(new URL(destination, "https://officialofferlinks.com"), 301);
    }
    return worker.fetch(request, env, context);
  },
};
