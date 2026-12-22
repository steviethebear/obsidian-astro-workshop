import { getCollection, type CollectionEntry } from 'astro:content';
import siteConfig from '../../site.config.json' with { type: 'json' };

export type VaultCollectionName = 'about' | 'projects' | 'writing' | 'notes' | 'pages';
export type VaultEntry = CollectionEntry<VaultCollectionName>;

export const SITE_CONFIG = siteConfig;
export const SITE_URL = siteConfig.siteUrl.replace(/\/+$/, '');

const EXCLUDED_BACKLINK_TARGETS = new Set(['welcome', 'notes', 'projects']);
const EXCLUDED_BACKLINK_SOURCES = new Set(['welcome', 'notes', 'projects', 'cv']);

const SECTION_SORT_RANK: Record<VaultCollectionName, number> = {
  writing: 0,
  projects: 1,
  notes: 2,
  about: 3,
  pages: 4,
};

export async function getAllVaultEntries(): Promise<VaultEntry[]> {
  const [about, projects, writing, notes, pages] = await Promise.all([
    getCollection('about'),
    getCollection('projects'),
    getCollection('writing'),
    getCollection('notes'),
    getCollection('pages'),
  ]);
  return [...about, ...projects, ...writing, ...notes, ...pages];
}

export function toCanonicalUrl(permalinkOrPath: string): string {
  const cleaned = permalinkOrPath.replace(/^\/+|\/+$/g, '');
  if (!cleaned) {
    return `${SITE_URL}/`;
  }
  return `${SITE_URL}/${cleaned}`;
}

export function sectionLabel(section: VaultCollectionName): string {
  switch (section) {
    case 'writing':
      return 'Essay';
    case 'projects':
      return 'Project';
    case 'notes':
      return 'Working Note';
    case 'about':
      return 'About';
    case 'pages':
      return 'Page';
  }
}

export function clusterSlug(cluster: string): string {
  return cluster
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

export function getBacklinksMap(entries: VaultEntry[]): Map<string, VaultEntry[]> {
  const byPermalink = new Map<string, VaultEntry>();
  for (const entry of entries) {
    byPermalink.set(entry.data.permalink, entry);
  }

  const map = new Map<string, VaultEntry[]>();
  const seen = new Map<string, Set<string>>();

  for (const source of entries) {
    const srcPerm = source.data.permalink;
    if (EXCLUDED_BACKLINK_SOURCES.has(srcPerm)) continue;

    for (const targetPerm of source.data.outboundLinks) {
      if (targetPerm === srcPerm) continue;
      if (EXCLUDED_BACKLINK_TARGETS.has(targetPerm)) continue;
      if (!byPermalink.has(targetPerm)) continue;

      let set = seen.get(targetPerm);
      if (!set) {
        set = new Set<string>();
        seen.set(targetPerm, set);
      }
      if (set.has(srcPerm)) continue;
      set.add(srcPerm);

      let list = map.get(targetPerm);
      if (!list) {
        list = [];
        map.set(targetPerm, list);
      }
      list.push(source);
    }
  }

  for (const list of map.values()) {
    list.sort((a, b) => {
      const rankDiff = SECTION_SORT_RANK[a.data.section] - SECTION_SORT_RANK[b.data.section];
      if (rankDiff !== 0) return rankDiff;
      return a.data.title.localeCompare(b.data.title);
    });
  }

  return map;
}

export interface ProjectCardData {
  permalink: string;
  title: string;
  role: string;
  stack?: string;
  imageAsset?: string;
  summary: string;
  entry: VaultEntry;
}

const PROJECT_BADGES: Record<string, { role: string; stack?: string }> = {};

function stripInlineMarkdown(text: string): string {
  return text
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/[*_`]+/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function firstAssetFromBody(body: string | undefined): string | undefined {
  if (!body) return undefined;
  const m = body.match(/!\[[^\]]*\]\(\.\.\/_assets\/([^)\s]+)\)/);
  return m?.[1];
}

export function parseProjectsOverview(
  overviewBody: string | undefined,
  projectEntries: VaultEntry[]
): ProjectCardData[] {
  const byPerm = new Map(projectEntries.map((e) => [e.data.permalink, e]));
  const result: ProjectCardData[] = [];
  const seen = new Set<string>();

  if (overviewBody) {
    const activeSection = overviewBody.split(/\n---\s*\n|\n##\s+Archived Experiments\b/i)[0] ?? '';
    const headingRe = /^##\s+\[([^\]]+)\]\(\/([^)\s]+)\)\s*$/gm;
    const matches = Array.from(activeSection.matchAll(headingRe));

    for (let i = 0; i < matches.length; i += 1) {
      const m = matches[i];
      const permalink = m[2].replace(/^\/+|\/+$/g, '');
      const entry = byPerm.get(permalink);
      if (!entry || seen.has(permalink)) continue;

      const blockStart = (m.index ?? 0) + m[0].length;
      const blockEnd = i + 1 < matches.length ? (matches[i + 1].index ?? activeSection.length) : activeSection.length;
      const block = activeSection.slice(blockStart, blockEnd).trim();
      const imageAsset = firstAssetFromBody(block) ?? entry.data.bannerAsset ?? firstAssetFromBody(entry.body);

      const summaryRaw = block
        .split(/\n\s*\n/)
        .map((p) => p.trim())
        .filter((p) => p && !p.startsWith('!['))
        .join(' ');

      const badge = PROJECT_BADGES[permalink] ?? { role: 'Project' };
      result.push({
        permalink,
        title: entry.data.title,
        role: badge.role,
        stack: badge.stack,
        imageAsset,
        summary: stripInlineMarkdown(summaryRaw) || entry.data.description || '',
        entry,
      });
      seen.add(permalink);
    }
  }

  for (const entry of projectEntries) {
    const permalink = entry.data.permalink;
    if (seen.has(permalink) || permalink === 'projects') continue;
    const badge = PROJECT_BADGES[permalink] ?? { role: 'Project' };
    result.push({
      permalink,
      title: entry.data.title,
      role: badge.role,
      stack: badge.stack,
      imageAsset: entry.data.bannerAsset ?? firstAssetFromBody(entry.body),
      summary: entry.data.description || '',
      entry,
    });
    seen.add(permalink);
  }

  return result;
}

export interface WorthReadingItem {
  title: string;
  href: string;
  author?: string;
  note: string;
}

export function parseWorthReadingItems(
  body: string | undefined,
  limit = 3
): WorthReadingItem[] {
  if (!body) return [];
  const items: WorthReadingItem[] = [];
  const lines = body.replace(/\r\n/g, '\n').split('\n');

  for (let i = 0; i < lines.length && items.length < limit; i += 1) {
    const line = lines[i].trim();
    const m = line.match(
      /^-\s+\*\*\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)(?:\s+[—–-]\s+([^*]+?))?\*\*\s*$/
    );
    if (!m) continue;

    const noteLines: string[] = [];
    for (let j = i + 1; j < lines.length; j += 1) {
      const next = lines[j];
      if (!next.trim() || next.trim().startsWith('- ') || next.trim().startsWith('## ')) {
        break;
      }
      noteLines.push(next.trim());
    }

    items.push({
      title: m[1].trim(),
      href: m[2].trim(),
      author: m[3]?.trim() || undefined,
      note: stripInlineMarkdown(noteLines.join(' ')),
    });
  }

  return items;
}

export interface NoteGraphNode {
  id: string;
  title: string;
  href: string;
  kind: string;
  clusterKey: string;
  color: string;
  degree: number;
}

export interface NoteGraphEdge {
  source: string;
  target: string;
}

export interface NoteGraphData {
  nodes: NoteGraphNode[];
  edges: NoteGraphEdge[];
}

export const CLUSTER_PALETTE = ['#0b6bcb', '#d9483b', '#3f7d58', '#6a4c93'] as const;
export const DEFAULT_CLUSTER_NAME = 'More Notes';

export function clusterKey(cluster?: string): string {
  const raw = (cluster ?? '').trim() || DEFAULT_CLUSTER_NAME;
  return clusterSlug(raw) || 'more-notes';
}

export interface ClusterGroup {
  name: string;
  slug: string;
  accent: string;
  notes: VaultEntry[];
}

export function groupNotesByCluster(noteEntries: VaultEntry[]): ClusterGroup[] {
  const sorted = [...noteEntries].sort(
    (a, b) =>
      (a.data.clusterOrder ?? 999) - (b.data.clusterOrder ?? 999) ||
      a.data.title.localeCompare(b.data.title)
  );
  const groups: ClusterGroup[] = [];
  const bySlug = new Map<string, ClusterGroup>();
  for (const note of sorted) {
    const name = (note.data.cluster ?? '').trim() || DEFAULT_CLUSTER_NAME;
    const slug = clusterKey(name);
    let group = bySlug.get(slug);
    if (!group) {
      group = {
        name,
        slug,
        accent: CLUSTER_PALETTE[groups.length % CLUSTER_PALETTE.length],
        notes: [],
      };
      bySlug.set(slug, group);
      groups.push(group);
    }
    group.notes.push(note);
  }
  return groups;
}

export function buildClusterColorMap(noteEntries: VaultEntry[]): Map<string, string> {
  const clusterColorMap = new Map<string, string>();
  for (const group of groupNotesByCluster(noteEntries)) {
    clusterColorMap.set(group.slug, group.accent);
  }
  return clusterColorMap;
}

function nodeColorForEntry(entry: VaultEntry, clusterColorMap?: Map<string, string>): string {
  if (entry.data.section === 'notes') {
    return clusterColorMap?.get(clusterKey(entry.data.cluster)) ?? CLUSTER_PALETTE[0];
  }
  if (entry.data.section === 'writing') return '#b45309';
  if (entry.data.section === 'projects') return '#6a4c93';
  return '#475569';
}

function nodeKindForEntry(entry: VaultEntry): string {
  if (entry.data.section === 'notes') {
    return entry.data.cluster ?? 'Working Note';
  }
  return sectionLabel(entry.data.section);
}

function nodeClusterKey(entry: VaultEntry): string {
  if (entry.data.section === 'notes') {
    return clusterKey(entry.data.cluster);
  }
  return entry.data.section;
}

export function buildNotesGraphData(
  allEntries: VaultEntry[],
  backlinksMap: Map<string, VaultEntry[]>
): NoteGraphData {
  const byPermalink = new Map(allEntries.map((e) => [e.data.permalink, e]));
  const excluded = new Set(['welcome', 'notes', 'projects', 'cv']);
  const nodeMap = new Map<string, VaultEntry>();

  const noteEntries = allEntries.filter(
    (e) => e.data.section === 'notes' && e.data.permalink !== 'notes'
  );

  // Include all working notes plus directly connected essays/projects
  for (const note of noteEntries) {
    nodeMap.set(note.data.permalink, note);
    for (const targetPerm of note.data.outboundLinks) {
      if (excluded.has(targetPerm) || targetPerm === note.data.permalink) continue;
      const target = byPermalink.get(targetPerm);
      if (target) nodeMap.set(targetPerm, target);
    }
    for (const src of backlinksMap.get(note.data.permalink) ?? []) {
      if (excluded.has(src.data.permalink) || src.data.permalink === note.data.permalink) continue;
      nodeMap.set(src.data.permalink, src);
    }
  }

  const nodeIds = new Set(nodeMap.keys());
  const edgeKeys = new Set<string>();
  const edges: NoteGraphEdge[] = [];
  const degreeMap = new Map<string, number>();

  for (const [srcId, srcEntry] of nodeMap.entries()) {
    for (const targetId of srcEntry.data.outboundLinks) {
      if (srcId === targetId || !nodeIds.has(targetId)) continue;
      const pairKey = srcId < targetId ? `${srcId}::${targetId}` : `${targetId}::${srcId}`;
      if (edgeKeys.has(pairKey)) continue;
      edgeKeys.add(pairKey);
      edges.push({ source: srcId, target: targetId });
      degreeMap.set(srcId, (degreeMap.get(srcId) ?? 0) + 1);
      degreeMap.set(targetId, (degreeMap.get(targetId) ?? 0) + 1);
    }
  }

  const clusterColorMap = buildClusterColorMap(noteEntries);

  const nodes: NoteGraphNode[] = Array.from(nodeMap.values()).map((entry) => ({
    id: entry.data.permalink,
    title: entry.data.title,
    href: `/${entry.data.permalink}`,
    kind: nodeKindForEntry(entry),
    clusterKey: nodeClusterKey(entry),
    color: nodeColorForEntry(entry, clusterColorMap),
    degree: degreeMap.get(entry.data.permalink) ?? 0,
  }));

  return { nodes, edges };
}
