export default {
  async fetch(request) {
    const url = new URL(request.url);

    if (url.pathname === "/health") {
      return new Response(JSON.stringify({ status: "ok" }), {
        headers: { "content-type": "application/json" },
      });
    }

    return new Response("ModelBridge Cloudflare Worker", {
      headers: { "content-type": "text/plain" },
    });
  },
};
