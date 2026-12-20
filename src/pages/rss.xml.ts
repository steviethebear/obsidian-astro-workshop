import rss from '@astrojs/rss';
import type { APIContext } from 'astro';
import { getCollection } from 'astro:content';
import { SITE_CONFIG, SITE_URL } from '../lib/content';

export async function GET(context: APIContext) {
  const writing = (await getCollection('writing'))
    .filter((entry) => entry.data.permalink !== 'writing')
    .sort((a, b) => b.data.published.localeCompare(a.data.published));

  return rss({
    title: `${SITE_CONFIG.siteName} — ${SITE_CONFIG.authorName}`,
    description: SITE_CONFIG.rssDescription,
    site: context.site ?? SITE_URL,
    trailingSlash: false,
    items: writing.map((entry) => ({
      title: entry.data.title,
      pubDate: new Date(`${entry.data.published}T12:00:00Z`),
      description: entry.data.description ?? '',
      link: `/${entry.data.permalink}`,
    })),
  });
}
