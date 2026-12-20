import type { APIRoute } from 'astro';
import { clusterSlug, getAllVaultEntries, toCanonicalUrl } from '../lib/content';

function escapeXml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&apos;');
}

export const GET: APIRoute = async () => {
  const entries = await getAllVaultEntries();
  const urls = new Map<string, string | undefined>();

  // Core routes
  urls.set(toCanonicalUrl('/'), undefined);
  urls.set(toCanonicalUrl('/writing'), undefined);

  const seenClusters = new Set<string>();
  for (const entry of entries) {
    const loc = toCanonicalUrl(entry.data.permalink);
    const lastmod = entry.data.updated ?? entry.data.published;
    urls.set(loc, lastmod);
    if (entry.data.section === 'notes' && entry.data.permalink !== 'notes') {
      const cname = entry.data.cluster ?? 'More Notes';
      const cSlug = clusterSlug(cname);
      if (!seenClusters.has(cSlug)) {
        seenClusters.add(cSlug);
        urls.set(toCanonicalUrl(`/notes/category/${cSlug}`), undefined);
      }
    }
  }

  const body = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ...Array.from(urls.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([loc, lastmod]) => {
        const lm = lastmod ? `<lastmod>${escapeXml(lastmod)}</lastmod>` : '';
        return `  <url><loc>${escapeXml(loc)}</loc>${lm}</url>`;
      }),
    '</urlset>',
    '',
  ].join('\n');

  return new Response(body, {
    headers: {
      'Content-Type': 'application/xml; charset=utf-8',
    },
  });
};
