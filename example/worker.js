import { summarize } from './format.js';
export default {
  async fetch(request, env, ctx) {
    if (new URL(request.url).pathname !== '/summary') return new Response('missing', { status: 404 });
    if (request.method !== 'POST') return new Response('method', { status: 405, headers: { Allow: 'POST' } });
    try {
      const { text } = await request.json();
      if (typeof text !== 'string') throw new TypeError();
      ctx.waitUntil(Promise.resolve());
      return Response.json({ ...summarize(text), group: env.GROUP });
    } catch { return new Response('invalid', { status: 400 }); }
  }
};
