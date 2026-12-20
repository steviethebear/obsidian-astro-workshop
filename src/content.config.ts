import { defineCollection, z } from 'astro:content';
import { glob } from 'astro/loaders';

const connectionSchema = z.object({
  label: z.string(),
  href: z.string(),
  context: z.string().default(''),
});

const vaultEntrySchema = z.object({
  title: z.string(),
  permalink: z.string(),
  section: z.enum(['about', 'projects', 'writing', 'notes', 'pages']),
  published: z.string(),
  updated: z.string().optional(),
  featured: z.boolean().optional(),
  tags: z.array(z.string()).default([]),
  cssclasses: z.array(z.string()).default([]),
  banner: z.string().optional(),
  bannerAsset: z.string().optional(),
  description: z.string().optional(),
  readingTime: z.number().int().positive().default(1),
  outboundLinks: z.array(z.string()).default([]),
  cluster: z.string().optional(),
  clusterOrder: z.number().int().nonnegative().optional(),
  connections: z.array(connectionSchema).default([]),
  sourceHtml: z.string().optional(),
  sourcePath: z.string(),
});

export const SECTION_NAMES = ['about', 'projects', 'writing', 'notes', 'pages'] as const;

export const collections = {
  about: defineCollection({
    loader: glob({ pattern: '**/*.md', base: './src/content/about' }),
    schema: vaultEntrySchema,
  }),
  projects: defineCollection({
    loader: glob({ pattern: '**/*.md', base: './src/content/projects' }),
    schema: vaultEntrySchema,
  }),
  writing: defineCollection({
    loader: glob({ pattern: '**/*.md', base: './src/content/writing' }),
    schema: vaultEntrySchema,
  }),
  notes: defineCollection({
    loader: glob({ pattern: '**/*.md', base: './src/content/notes' }),
    schema: vaultEntrySchema,
  }),
  pages: defineCollection({
    loader: glob({ pattern: '**/*.md', base: './src/content/pages' }),
    schema: vaultEntrySchema,
  }),
};
