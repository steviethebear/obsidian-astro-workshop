import { defineConfig } from 'astro/config';
import siteConfig from './site.config.json' with { type: 'json' };

export default defineConfig({
  site: siteConfig.siteUrl,
  output: 'static',
  trailingSlash: 'never',
  build: {
    format: 'file',
  },
  markdown: {
    shikiConfig: {
      theme: 'github-light',
    },
  },
});
